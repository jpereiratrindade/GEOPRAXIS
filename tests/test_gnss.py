import csv
import io
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import rasterio

from gnss_support import fixture
from geopraxis.gnss.adapter import load_plan, select_points
from geopraxis.gnss.common import read_json, sha, write_new
from geopraxis.gnss.control import validate_controls
from geopraxis.gnss.exporter import export, preview, verify_export
from geopraxis.gnss.field import import_field, reconstruct
from geopraxis.gnss.products import apply_surface, volumes
from geopraxis.gnss.promark import HEADER, HEADER_PATH, Horizontal, encode
from geopraxis.gnss.release import history, operational_gate, transition, revoke


class GNSSTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.plan,self.controls,self.evidence=fixture(self.root)
        self.surface={'type':'final'};self.registry=self.root/'release'

    def release(self):
        transition(self.registry,'CONFERIDO',self.plan,self.surface,'reviewer',self.evidence,self.controls)
        return transition(self.registry,'LIBERADO',self.plan,self.surface,'supervisor',self.evidence,self.controls)

    def test_bytes_header_contract_and_repeatability(self):
        p=self.plan.vertices
        tf=Horizontal(self.plan.crs)
        data=encode(p,tf,'PRELIMINAR')
        self.assertEqual(data[:len(HEADER)],HEADER)
        self.assertEqual(HEADER,b'\r\n'.join(HEADER_PATH.read_bytes().splitlines()))
        self.assertFalse(data.startswith(b'\xef\xbb\xbf'))
        self.assertFalse(data.endswith(b'\n'))
        self.assertNotIn(b'\n',data.replace(b'\r\n',b''))
        rows=list(csv.reader(data.decode('ascii').splitlines()[2:]))
        for r in rows:
            self.assertEqual(len(r),29);self.assertEqual(r[2],r[6]);self.assertEqual(r[3],r[5]);self.assertEqual(r[4],r[7])
            self.assertTrue(all(x=='' for x in r[8:]));self.assertIn('PREL_NAO_EXEC',r[1])
        self.assertEqual(data,encode(p,tf,'PRELIMINAR'))
        with self.assertRaises(ValueError):encode(p+p,tf,'PRELIMINAR')
        bad=[dict(p[0],z=float('nan'))]
        with self.assertRaises(ValueError):encode(bad,tf,'PRELIMINAR')
        with self.assertRaises(ValueError):tf.xy(p[0]['n'],p[0]['e'])

    def test_grid_residual_areas_and_selection(self):
        vs,cs=select_points(self.plan)
        self.assertEqual((len(vs),len(cs)),(5,529))
        self.assertAlmostEqual(sum(c['area_m2'] for c in cs),324)
        self.assertAlmostEqual(min(c['area_m2'] for c in cs),.16)
        _,coarse=select_points(self.plan,1.6)
        self.assertAlmostEqual(sum(c['area_m2'] for c in coarse),324)
        self.assertEqual(len(coarse),144)
        self.assertEqual(len(select_points(self.plan,faixa=1)[1]),23)
        with self.assertRaises(ValueError):select_points(self.plan,.4)
        with self.assertRaises(ValueError):select_points(self.plan,quadro='Q99')

    def test_corrupt_source_cota_duplicate_crs_and_missing(self):
        source=Path(self.plan.source_paths['cells'])
        original=source.read_text();source.write_text(original+original.splitlines()[1]+'\n')
        with self.assertRaises(ValueError):load_plan(self.root/'quadros','TEST','v1','18x18')
        source.write_text(original.replace(',100.0,',',999.0,',1))
        with self.assertRaises(ValueError):load_plan(self.root/'quadros','TEST','v1','18x18')
        source.write_text(original)
        with self.assertRaises((FileNotFoundError,ValueError)):load_plan(self.root/'quadros','TEST','v1','18x18','other')
        with rasterio.open(self.plan.terrain,'r+') as dst:dst.crs='EPSG:32722'
        with self.assertRaises(ValueError):load_plan(self.root/'quadros','TEST','v1','18x18',terrain=self.plan.terrain)

    def test_control_and_gate_lifecycle(self):
        report=validate_controls(self.controls,self.plan)
        self.assertTrue(report['passed']);self.assertEqual(report['offset_m'],2.5)
        with self.assertRaises(ValueError):operational_gate(self.registry,self.plan,self.surface)
        transition(self.registry,'CONFERIDO',self.plan,self.surface,'reviewer',self.evidence,self.controls)
        with self.assertRaises(ValueError):transition(self.registry,'LIBERADO',self.plan,self.surface,'reviewer',self.evidence,self.controls)
        transition(self.registry,'LIBERADO',self.plan,self.surface,'supervisor',self.evidence,self.controls)
        self.assertEqual(operational_gate(self.registry,self.plan,self.surface)['status'],'LIBERADO')
        with self.assertRaises(ValueError):operational_gate(self.registry,self.plan,{'type':'subleito'})
        transition(self.registry,'REVOGADO',self.plan,self.surface,'supervisor',reason='synthetic revocation')
        with self.assertRaises(ValueError):operational_gate(self.registry,self.plan,self.surface)
        self.assertEqual(len(history(self.registry)),3)

    def test_bad_controls_offset_trend_and_datum(self):
        config=read_json(self.controls)
        config['controls'][-1]['gnss_h']+=1
        altered=self.root/'bad.json';write_new(altered,config)
        report=validate_controls(altered,self.plan);self.assertFalse(report['passed'])
        config['controls']=config['controls'][:1];altered.write_text(json.dumps(config))
        with self.assertRaises(ValueError):validate_controls(altered,self.plan)
        config=read_json(self.controls);config['target_vertical_type']='ORTHOMETRIC';altered.write_text(json.dumps(config))
        with self.assertRaises(ValueError):validate_controls(altered,self.plan)
        config=read_json(self.controls);config['controls'][0]['gnss_e']+=1;altered.write_text(json.dumps(config))
        self.assertFalse(validate_controls(altered,self.plan)['passed'])

    def test_export_offset_integrity_and_revocation(self):
        self.release()
        out=export(self.plan,self.root/'product',operational=True,release=self.registry,aggregated=True)
        manifest=verify_export(out)
        self.assertEqual(manifest['offset_m'],2.5)
        file=next(out.rglob('GP18XYZ.csv'))
        row=next(csv.reader(file.read_text().splitlines()[2:]))
        self.assertEqual(row[4],'102.500')
        with self.assertRaises(ValueError):export(self.plan,out)
        with self.assertRaises(ValueError):export(self.plan,self.root/'xy',mode='XY',operational=True,release=self.registry)
        transition(self.registry,'REVOGADO',self.plan,self.surface,'supervisor',reason='revoked')
        with self.assertRaises(ValueError):verify_export(out)

    def test_preliminary_xy_and_repetition(self):
        one=export(self.plan,self.root/'one',aggregated=True,mode='XY')
        two=export(self.plan,self.root/'two',aggregated=True,mode='XY')
        a=next(one.rglob('GP18XY.csv'));b=next(two.rglob('GP18XY.csv'))
        self.assertEqual(a.read_bytes(),b.read_bytes());self.assertIn('PRELIMINAR_NAO_EXECUTAR',str(a))
        rows=list(csv.reader(a.read_text().splitlines()[2:]));self.assertEqual(rows[0][4],'0.000')
        self.assertIn('XY_Z_ZERO',rows[0][1])
        a.write_bytes(a.read_bytes()+b'x')
        with self.assertRaises(ValueError):verify_export(one)

    def test_surfaces_and_nodata(self):
        config=dict(type='subleito',soil_management='approved',storage='separate',compaction='documented',
            bulking='documented',approval='test',responsible='engineer',date='2026-12-01',approved=True,
            evidence=[dict(path=self.evidence['soil']['path'],sha256=self.evidence['soil']['sha256'])],depth_m=.2,recomposition_m=.15)
        vs,cs=select_points(self.plan)
        a,b=apply_surface(self.plan,vs,cs,config)
        self.assertAlmostEqual(a[0]['z'],99.85)
        config['type']='decape';a,b=apply_surface(self.plan,vs,cs,config)
        self.assertAlmostEqual(a[0]['z'],99.8)
        with rasterio.open(self.plan.terrain,'r+') as dst:dst.write(np.full((40,40),-9999,dtype='float32'),1)
        with self.assertRaises(ValueError):apply_surface(self.plan,vs,cs,config)
        with self.assertRaises(ValueError):apply_surface(self.plan,vs,cs,{'type':'subleito'})

    def test_approval_invalidated_by_source_and_evidence(self):
        self.release()
        path=Path(self.plan.source_paths['cells']);path.write_text(path.read_text()+'\n')
        changed=load_plan(self.root/'quadros','TEST','v1','18x18',terrain=self.plan.terrain)
        with self.assertRaises(ValueError):operational_gate(self.registry,changed,self.surface)
        Path(self.evidence['soil']['path']).write_text('changed')
        with self.assertRaises(ValueError):operational_gate(self.registry,self.plan,self.surface)

    def test_field_recovery_signed_comparison_and_reconstruction(self):
        self.release();out=export(self.plan,self.root/'product',operational=True,release=self.registry,aggregated=True)
        projected=next(out.rglob('GP18XYZ.csv'))
        with self.assertRaises(ValueError):import_field(projected,out,self.root/'invalid','TEST_ELLIPSOID','base','observer',self.evidence['soil']['path'])
        rows=list(csv.reader(projected.read_text().splitlines()[2:]))
        for i,r in enumerate(rows):
            r[1]='OBSERVED_GROUND';r[4]=r[7]=str(102.5+(.01 if i%2 else -.01))
            r[13]='FIXED';r[15]=r[16]='0.005'
            r[17:24]=['2026','12','1','12','0','0','0'];r[25]='2'
        raw=self.root/'field.csv';buf=io.StringIO(newline='');csv.writer(buf,lineterminator='\r\n').writerows(rows)
        raw.write_bytes(HEADER+b'\r\n'+buf.getvalue().removesuffix('\r\n').encode('ascii'))
        field=import_field(raw,out,self.root/'return','TEST_ELLIPSOID','base','observer',self.evidence['soil']['path'])
        obs=read_json(field/'observacoes.json')['observations']
        self.assertTrue(all(p['qualified'] for p in obs))
        self.assertLess(min(p['executed_minus_planned_m'] for p in obs),0)
        self.assertGreater(max(p['executed_minus_planned_m'] for p in obs),0)
        result=reconstruct(field,self.root/'executed')
        self.assertTrue((result/'executado_menos_projetado_m.tif').exists())

    def test_negative_offset_and_mass_balance(self):
        config=read_json(self.controls)
        for r in config['controls']:r['gnss_h']=97.5
        self.controls.write_text(json.dumps(config))
        report=validate_controls(self.controls,self.plan)
        self.assertTrue(report['passed']);self.assertEqual(report['offset_m'],-2.5)
        surface=dict(type='subleito',soil_management='approved',storage='separate',compaction='documented',
            bulking='documented',approval='test',responsible='engineer',date='2026-12-01',approved=True,
            evidence=[dict(path=self.evidence['soil']['path'],sha256=self.evidence['soil']['sha256'])],
            depth_m=.2,recomposition_m=.15,topsoil_density_kg_m3=1200,subsoil_density_kg_m3=1500,
            recomposition_density_kg_m3=1300,loss_fraction=.1,transport_factor=1.2)
        result=volumes(self.plan,self.plan.cells,surface)
        self.assertAlmostEqual(result['topsoil_geometric_m3'],64.8)
        self.assertAlmostEqual(result['recomposition_geometric_m3'],48.6)
        self.assertAlmostEqual(result['topsoil_mass_balance_kg'],6804)
        self.assertAlmostEqual(result['topsoil_transported_m3'],77.76)

    def test_history_tampering_and_revocation_without_sources(self):
        self.release()
        last=self.registry/'000002.json';original=last.read_text()
        event=read_json(last);event['responsible']='changed';last.write_text(json.dumps(event))
        with self.assertRaises(ValueError):operational_gate(self.registry,self.plan,self.surface)
        last.write_text(original)
        Path(self.evidence['soil']['path']).unlink()
        Path(self.plan.source_paths['cells']).unlink()
        self.assertEqual(revoke(self.registry,'responsible','missing evidence')['status'],'REVOGADO')
        with self.assertRaises(ValueError):operational_gate(self.registry,self.plan,self.surface)

    def test_grid_is_bound_to_release_and_manifest_tampering(self):
        self.release()
        with self.assertRaises(ValueError):preview(self.plan,grid=1.6,operational=True,release=self.registry)
        out=export(self.plan,self.root/'product',operational=True,release=self.registry)
        path=out/'manifesto.json';path.write_text(path.read_text()+' ')
        with self.assertRaises(ValueError):verify_export(out)

    def test_missing_approval_controls_nodata_and_columns(self):
        evidence={k:dict(v) for k,v in self.evidence.items()};evidence['soil']['approved']=False
        with self.assertRaises(ValueError):transition(self.registry,'CONFERIDO',self.plan,self.surface,'reviewer',evidence,self.controls)
        config=read_json(self.controls);config['controls'][0]['terrain_z']=float('nan')
        self.controls.write_text(json.dumps(config))
        with self.assertRaises(ValueError):validate_controls(self.controls,self.plan)
        bad=self.root/'broken.csv';bad.write_bytes(HEADER+b'\r\nQ01A,OBS,1,2')
        from geopraxis.gnss.promark import decode
        with self.assertRaises(ValueError):decode(bad)


if __name__=='__main__':unittest.main()
