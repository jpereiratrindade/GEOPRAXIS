import csv
import io
import json
from pathlib import Path
import tempfile
import unittest

from gnss_support import fixture
from geopraxis.gnss.exporter import export
from geopraxis.spatial import load_vector
from geopraxis.csv_layers import csv_layer


class CSVLayerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.plan,_,_=fixture(self.root)

    def test_native_all_and_xyz_recover_explicit_quad(self):
        folder=export(self.plan,self.root/'export',all_points=True)
        all_file=next(folder.rglob('GP18ALL.csv'))
        layer=load_vector(all_file)
        fs=layer['data']['features']
        self.assertEqual(sum(f['geometry']['type']=='Point' for f in fs),534)
        self.assertEqual(sum(f['geometry']['type']=='Polygon' for f in fs),1)
        self.assertEqual(fs[0]['properties']['csv_record_type'],'PROJECTED_REFERENCE')
        xyz=load_vector(next(folder.rglob('GP18XYZ.csv')))
        self.assertEqual(len(xyz['data']['features']),6)
        mal=load_vector(next(folder.rglob('GP18MAL.csv')))
        self.assertTrue(all(f['geometry']['type']=='Point' for f in mal['data']['features']))

    def test_result_csv_crs_and_geometry_companion(self):
        folder=Path(self.plan.source_paths['plots']).parent
        layer=load_vector(folder/'quadros.csv')
        self.assertEqual(len(layer['data']['features']),2)
        self.assertEqual(layer['data']['features'][1]['properties']['csv_geometry'],'ASSOCIATED_GEOJSON')
        self.assertIn(str((folder/'quadros.geojson').resolve()),layer['sources'])
        cells=load_vector(folder/'celulas_madal.csv')
        self.assertEqual(len(cells['data']['features']),529)
        self.assertEqual(cells['data']['features'][0]['id'],'Q01F01C01')
        (folder/'quadros.geojson').unlink()
        self.assertEqual(len(load_vector(folder/'quadros.csv')['data']['features']),1)

    def test_missing_crs_mixed_formats_and_nonspatial_tables(self):
        path=self.root/'local.csv'
        path.write_text('quadro,x_utm_m,y_utm_m\nQ01,783950,6527900\n')
        with self.assertRaises(ValueError):load_vector(path)
        self.assertEqual(len(load_vector(path,'EPSG:32721')['data']['features']),1)
        path.write_text('formato,quadro,ponto,E_m,N_m\n18x18,Q01,A,783950,6527900\n15x22,Q01,A,783951,6527901\n')
        with self.assertRaises(ValueError):load_vector(path,'EPSG:32721')
        self.assertEqual(len(load_vector(path,'EPSG:32721','18x18')['data']['features']),1)
        path.write_text('formato,corte_m3,aterro_m3\n18x18,10,10\n')
        with self.assertRaises(ValueError):load_vector(path)

    def test_duplicate_and_invalid_coordinates(self):
        path=self.root/'points.csv'
        path.write_text('ID,longitude,latitude\nA,-54,-31\nA,-54,-31\n')
        with self.assertRaises(ValueError):load_vector(path)
        path.write_text('ID,longitude,latitude\nA,nan,-31\n')
        with self.assertRaises(ValueError):load_vector(path)
        path.write_text('ID,longitude,latitude\nA,6527900,783950\n')
        with self.assertRaises(ValueError):load_vector(path)

    def test_native_field_records_are_not_inferred_as_project_polygons(self):
        from geopraxis.gnss.promark import HEADER
        folder=export(self.plan,self.root/'field-example',aggregated=True)
        path=next(folder.rglob('GP18XYZ.csv'))
        rs=list(csv.reader(path.read_text().splitlines()[2:]))
        for r in rs:r[13]='FIXED'
        buf=io.StringIO(newline='');csv.writer(buf,lineterminator='\r\n').writerows(rs)
        measured=self.root/'measured.csv';measured.write_bytes(HEADER+b'\r\n'+buf.getvalue().removesuffix('\r\n').encode('ascii'))
        layer=load_vector(measured)
        self.assertTrue(all(f['geometry']['type']=='Point' for f in layer['data']['features']))
        self.assertTrue(all(f['properties']['csv_record_type']=='FIELD_RECORD_UNVALIDATED' for f in layer['data']['features']))
