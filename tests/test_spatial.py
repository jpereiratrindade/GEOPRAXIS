import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from flask import Flask
import numpy as np
from pyproj import CRS, Transformer
import rasterio
from rasterio.transform import from_origin
import shapefile
from shapely.geometry import shape

from geopraxis.spatial import load_vector, evaluate, transform_feature, rectangle_feature, projected_geometry
from geopraxis.spatial_web import register


class SpatialTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.raster=self.root/'terrain.tif'
        with rasterio.open(self.raster,'w',driver='GTiff',width=100,height=100,count=1,dtype='float32',
                           crs='EPSG:32721',transform=from_origin(783900,6527950,1,1),nodata=-9999) as dst:
            values=100+np.tile(np.arange(100,dtype='float32')*.1,(100,1))
            dst.write(values,1)
        self.center=Transformer.from_crs(32721,3857,always_xy=True).transform(783950,6527900)
        self.feature=rectangle_feature('EPSG:32721',self.center,18,18)
        self.feature.update(id='D001',properties={})
        app=Flask(__name__)
        def path(body):
            p=Path(body['path'])
            if not p.is_file():raise ValueError('Arquivo inexistente.')
            return p
        register(app,self.root,path);self.client=app.test_client()
        self.payload=dict(raster=dict(path=str(self.raster)),features=[self.feature],cell_m=1)

    def make_shape(self):
        path=self.root/'quadros.shp'
        with shapefile.Writer(str(path),shapeType=shapefile.POLYGON) as writer:
            writer.field('quadro','C');writer.field('estado','C')
            writer.poly([[(783941,6527909),(783959,6527909),(783959,6527891),(783941,6527891),(783941,6527909)]])
            writer.record('Q01','planejado')
        path.with_suffix('.prj').write_text(CRS(32721).to_wkt())
        return path

    def test_shape_crs_attributes_and_zip(self):
        path=self.make_shape();result=load_vector(path)
        self.assertEqual(result['kind'],'vector')
        feature=result['data']['features'][0]
        self.assertEqual(feature['properties']['quadro'],'Q01')
        self.assertAlmostEqual(projected_geometry(feature,32721).area,324,places=4)
        archive=self.root/'shape.zip'
        with zipfile.ZipFile(archive,'w') as z:
            for component in self.root.glob('quadros.*'):z.write(component,component.name)
        self.assertEqual(len(load_vector(archive)['data']['features']),1)
        path.with_suffix('.prj').unlink()
        with self.assertRaises(ValueError):load_vector(path)
        self.assertEqual(len(load_vector(path,'EPSG:32721')['data']['features']),1)
        path.with_suffix('.dbf').unlink()
        with self.assertRaises(ValueError):load_vector(path,'EPSG:32721')

    def test_zip_path_traversal_and_missing_components(self):
        path=self.root/'bad.zip'
        with zipfile.ZipFile(path,'w') as z:z.writestr('../quadros.shp',b'bad')
        with self.assertRaises(ValueError):load_vector(path)
        response=self.client.post('/api/viewer/upload-vector',data={'vector':(io.BytesIO(path.read_bytes()),'bad.zip')})
        self.assertEqual(response.status_code,400)
        self.assertFalse(list((self.root/'campo_local'/'vetores').glob('*')))

    def test_valid_shape_upload(self):
        path=self.make_shape()
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z:
            for component in self.root.glob('quadros.*'):z.write(component,component.name)
        buf.seek(0)
        response=self.client.post('/api/viewer/upload-vector',data={'vector':(buf,'quadros.zip')})
        self.assertEqual(response.status_code,201,response.get_json())
        data=response.get_json()
        self.assertTrue(Path(data['ref']['path']).exists())
        self.assertEqual(data['data']['features'][0]['properties']['quadro'],'Q01')

    def test_move_resize_and_recalculate_balanced_level(self):
        original=evaluate(self.raster,[self.feature],cell_m=1)
        self.assertTrue(original['valid_geometry'])
        self.assertAlmostEqual(original['totals']['area_m2'],324,places=4)
        self.assertAlmostEqual(original['totals']['cut_m3'],original['totals']['fill_m3'])
        moved=transform_feature(self.feature,32721,dict(east_m=10,width_m=15,height_m=22,angle_deg=30))
        metric=projected_geometry(moved,32721)
        self.assertAlmostEqual(metric.area,330,places=4)
        self.assertAlmostEqual(metric.centroid.x,783960,places=4)
        updated=evaluate(self.raster,[moved],cell_m=1)
        self.assertGreater(updated['features'][0]['level_m'],original['features'][0]['level_m']+.8)
        self.assertEqual(self.feature['geometry']['coordinates'],self.payload['features'][0]['geometry']['coordinates'])

    def test_overlap_gap_outside_nodata_and_stale_target(self):
        duplicate=dict(self.feature,id='D002')
        result=evaluate(self.raster,[self.feature,duplicate],cell_m=1)
        self.assertFalse(result['valid_geometry']);self.assertIsNone(result['totals']['cut_m3'])
        self.assertIn('SOBREPOSICAO',result['features'][0]['issues'])
        close=transform_feature(duplicate,32721,dict(east_m=19))
        result=evaluate(self.raster,[self.feature,close],gap=2,cell_m=1)
        self.assertIn('CORREDOR_INSUFICIENTE',result['features'][0]['issues'])
        outside=transform_feature(self.feature,32721,dict(east_m=100))
        result=evaluate(self.raster,[outside],cell_m=1)
        self.assertIn('FORA_DO_RASTER',result['features'][0]['issues'])
        with rasterio.open(self.raster,'r+') as dst:
            values=dst.read(1);values[45:55,45:55]=-9999;dst.write(values,1)
        self.assertIn('NODATA',evaluate(self.raster,[self.feature],cell_m=1)['features'][0]['issues'])
        with self.assertRaises((ValueError,TypeError)):evaluate(self.raster,[self.feature],level_mode='specified')
        with self.assertRaises(ValueError):evaluate(self.raster,[self.feature,self.feature])

    def test_web_save_new_version_and_original_preserved(self):
        before=self.raster.read_bytes()
        response=self.client.post('/api/editor/evaluate',json=self.payload)
        self.assertEqual(response.status_code,200,response.get_json())
        response=self.client.post('/api/editor/save',json=self.payload)
        self.assertEqual(response.status_code,201,response.get_json())
        saved=response.get_json();folder=self.root/'campo_local'/'rascunhos'/saved['id']
        self.assertEqual(self.raster.read_bytes(),before)
        manifest=json.loads((folder/'manifesto.json').read_text())
        self.assertEqual(manifest['status'],'PRELIMINAR_NAO_LIBERADO')
        self.assertTrue((folder/'resumo.csv').exists())
        self.assertEqual(self.client.get(saved['url']).status_code,200)
        self.assertEqual(len(self.client.get('/api/editor/drafts').get_json()),1)
        response=self.client.post('/api/editor/save',json=self.payload)
        self.assertNotEqual(response.get_json()['id'],saved['id'])

    def test_mixed_sizes_manual_level_and_saved_csv_roundtrip(self):
        other=rectangle_feature('EPSG:32721',self.center,15,22)
        other.update(id='D002',properties={})
        other=transform_feature(other,32721,dict(east_m=30))
        result=evaluate(self.raster,[self.feature,other],gap=2,cell_m=1)
        self.assertTrue(result['valid_geometry'])
        self.assertAlmostEqual(result['totals']['area_m2'],654,places=4)
        manual=dict(self.feature,properties=dict(editor_requested_level_m=106))
        result=evaluate(self.raster,[manual],level_mode='specified',cell_m=1)
        self.assertEqual(result['features'][0]['level_m'],106)
        saved=self.client.post('/api/editor/save',json=self.payload).get_json()
        summary=self.root/'campo_local'/'rascunhos'/saved['id']/'resumo.csv'
        layer=load_vector(summary)
        self.assertEqual(len(layer['data']['features']),2)
        self.assertEqual(layer['data']['features'][1]['geometry']['type'],'Polygon')

    def test_csv_rounding_is_reported_without_field_tolerance(self):
        first=dict(self.feature,properties=dict(csv_coordinate_rounding_m=.001))
        second=transform_feature(dict(first,id='D002'),32721,dict(east_m=19.999))
        result=evaluate(self.raster,[first,second],gap=2,cell_m=1)
        self.assertTrue(result['valid_geometry'])
        self.assertIn('CORREDOR_NO_LIMITE_DO_CSV',result['features'][0]['warnings'])
        self.assertEqual(result['features'][0]['state'],'RESSALVA')
        self.assertLess(result['features'][0]['minimum_distance_m'],2)
        too_close=transform_feature(dict(first,id='D002'),32721,dict(east_m=19.9))
        self.assertFalse(evaluate(self.raster,[first,too_close],gap=2,cell_m=1)['valid_geometry'])

    def test_stale_raster_hash_blocks_edits(self):
        response=self.client.post('/api/editor/evaluate',json={**self.payload,'raster':dict(path=str(self.raster),expected_sources={str(self.raster):'invalid'})})
        self.assertEqual(response.status_code,400)



if __name__=='__main__':unittest.main()
