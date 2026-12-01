import csv
import os
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from gnss_support import fixture
from geopraxis.gnss.adapter import load_plan
from geopraxis.gnss.common import sha
from geopraxis.gnss.exporter import export, verify_export
from geopraxis.gnss.movement import annotate
from geopraxis.gnss.promark import HEADER, Horizontal, encode


def rows(path):
    return list(csv.reader(path.read_bytes().decode('ascii').splitlines()[2:]))


class MovementTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.plan,_,_=fixture(self.root)

    def test_all_equals_individual_files_and_keeps_xyz_mal(self):
        out=export(self.plan,self.root/'all',all_points=True)
        all_file=next(out.rglob('GP18ALL.csv'))
        individual=next(out.rglob('B18Q01.csv'))
        self.assertEqual(all_file.read_bytes(),individual.read_bytes())
        rs=rows(all_file);self.assertEqual(len(rs),534)
        self.assertEqual(len({r[0] for r in rs}),534)
        self.assertTrue(next(out.rglob('GP18XYZ.csv')).is_file())
        self.assertTrue(next(out.rglob('GP18MAL.csv')).is_file())
        for r in rs:
            self.assertEqual(r[4],'100.000')
            self.assertIn('_NV0.0CM',r[1])
            self.assertEqual(len(r),29);self.assertTrue(all(v=='' for v in r[8:]))
        # Média de células varia; centro pontual é 100 no raster e o ajuste é zero.
        self.assertNotEqual(self.plan.cells[0]['terrain_mean'],100)
        manifest=verify_export(out)
        self.assertEqual(manifest['counts']['total'],534)
        self.assertFalse(manifest['capacity']['hardware_validated'])
        self.assertIsNone(manifest['capacity']['maximum_points'])
        again=export(self.plan,self.root/'again',all_points=True)
        self.assertEqual(sha(all_file),sha(next(again.rglob('GP18ALL.csv'))))

    def test_point_sign_mixed_and_target_is_not_cm(self):
        points=[]
        for suffix,delta in [('A',-77.1),('B',95.2),('C',0)]:
            p=dict(self.plan.vertices[0],id='Q01'+suffix,adjustment_cm=delta,mixed=suffix=='B')
            points.append(p)
        rs=list(csv.reader(encode(points,Horizontal(self.plan.crs),'PRELIMINAR').decode('ascii').splitlines()[2:]))
        self.assertIn('_CT77.1CM',rs[0][1]);self.assertIn('_AT95.2CM_MISTA',rs[1][1]);self.assertIn('_NV0.0CM',rs[2][1])
        self.assertTrue(all(r[4]=='100.000' for r in rs))
        p=dict(self.plan.cells[0],cut_m3=.1,fill_m3=.2)
        _,cs=annotate(self.plan,[],[p],{'type':'final'})
        self.assertTrue(cs[0]['mixed']);self.assertEqual(cs[0]['adjustment_cm'],0)

    def test_missing_point_source_and_filters_are_blocked(self):
        plan=load_plan(self.root/'quadros','TEST','v1','18x18')
        with self.assertRaises(ValueError):export(plan,self.root/'missing',all_points=True)
        with self.assertRaises(ValueError):export(self.plan,self.root/'filtered',all_points=True,quadro='Q01')
        with self.assertRaises(ValueError):export(self.plan,self.root/'xy',all_points=True,mode='XY')
        with self.assertRaises(ValueError):export(self.plan,self.root/'unreleased',all_points=True,operational=True)


@unittest.skipUnless(os.environ.get('GEOPRAXIS_CM_ZIP') and os.environ.get('GEOPRAXIS_EXISTING_PLAN'),
                     'Integração CM privada não solicitada.')
class MovementPackageIntegration(unittest.TestCase):
    def test_real_all_counts_descriptions_and_concatenation(self):
        with tempfile.TemporaryDirectory() as tmp, ZipFile(os.environ['GEOPRAXIS_CM_ZIP']) as z:
            root=Path(tmp)
            for name in z.namelist():
                if name.endswith('.csv') and (name.startswith('REGERAR_NO_PC/18x18/') or name.startswith('REGERAR_NO_PC/15x22/')):
                    dest=root/Path(name);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(z.read(name))
            for fmt,code,count in [('18x18','18',8010),('15x22','15',9666)]:
                plan=load_plan(os.environ['GEOPRAXIS_EXISTING_PLAN'],'GP-CASO-0001','telado-v1',fmt,movement_source=root/'REGERAR_NO_PC')
                out=export(plan,root/code,all_points=True)
                all_file=next(out.rglob(f'GP{code}ALL.csv'));all_rows=rows(all_file)
                self.assertEqual(len(all_rows),count)
                expected=[]
                for q in sorted(plan.plots):expected.extend(rows(next(out.rglob(f'B{code}{q}.csv'))))
                self.assertEqual(all_rows,expected)
                self.assertEqual(len({r[0] for r in all_rows}),count)
                original=list(csv.reader(z.read(f'SD_REFERENCIA_CM_NAO_LIBERADO/P{code}ALL.csv').decode('ascii').splitlines()[2:]))
                by_id={r[0]:r for r in original}
                for r in all_rows:
                    reference=by_id[r[0]]
                    self.assertEqual(r[1].replace('PREL_NAO_EXEC_','PREL_'),reference[1])
                    self.assertAlmostEqual(float(r[2]),float(reference[2]),delta=1.0001e-8)
                    self.assertAlmostEqual(float(r[3]),float(reference[3]),delta=1.0001e-8)
                    self.assertAlmostEqual(float(r[4]),float(reference[4]),delta=.001001)
                manifest=verify_export(out)
                for key in ('movement_cells','movement_vertices'):self.assertIn(key,manifest['sources'])
