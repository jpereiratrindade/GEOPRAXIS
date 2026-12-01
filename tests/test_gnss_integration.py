"""Integração opcional com pacote privado. CI executa somente dados sintéticos."""
import csv
import io
import os
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from geopraxis.gnss.adapter import load_plan
from geopraxis.gnss.exporter import export
from geopraxis.gnss.promark import HEADER_PATH, Horizontal


@unittest.skipUnless(os.environ.get('GEOPRAXIS_FIELD_ZIP'), 'Pacote privado não solicitado.')
class FieldPackageIntegration(unittest.TestCase):
    def test_real_header_xy_xyz_counts_cells_and_repetition(self):
        with ZipFile(os.environ['GEOPRAXIS_FIELD_ZIP']) as z, tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); sources=root/'fontes';sources.mkdir()
            for name in z.namelist():
                if '/fontes/' in name and not name.endswith('/'):
                    (sources/Path(name).name).write_bytes(z.read(name))
            self.assertEqual(HEADER_PATH.read_bytes(),(sources/'cabecalho_promark.txt').read_bytes())
            for fmt,code,nq,nc in [('18x18','18',15,7935),('15x22','15',18,9576)]:
                plan=load_plan(sources,'GP-CASO-0001','telado-v1',fmt,package=True)
                self.assertEqual((len(plan.plots),len(plan.vertices),len(plan.cells)),(nq,5*nq,nc))
                native=z.read(f'GEOPRAXIS_CAMPO/SD_HORIZONTAL/GP{code}XY.csv')
                accepted={r[0]:r for r in csv.reader(native.decode('ascii').splitlines()[2:])}
                tf=Horizontal(plan.crs)
                for point in plan.vertices:
                    lon,lat=tf.xy(point['e'],point['n']);r=accepted[point['id']]
                    self.assertLessEqual(abs(lon-float(r[2])),1.0001e-8)
                    self.assertLessEqual(abs(lat-float(r[3])),1.0001e-8)
                output=export(plan,root/code,aggregated=True)
                xyz=next(output.rglob(f'GP{code}XYZ.csv'))
                rows=list(csv.reader(xyz.read_text().splitlines()[2:]));self.assertEqual(len(rows),nq*5)
                for r in rows:self.assertAlmostEqual(float(r[4]),plan.plots[r[0][:-1]]['cota_projetada_m'],delta=.000501)
                reference=z.read(f'GEOPRAXIS_CAMPO/SD_XYZ_PRELIMINAR_NAO_EXECUTAR/GP{code}XYZ.csv')
                refs={r[0]:r for r in csv.reader(reference.decode('ascii').splitlines()[2:])}
                for r in rows:self.assertEqual(r,refs[r[0]])
                mal=next(output.rglob(f'GP{code}MAL.csv'))
                self.assertEqual(len(mal.read_text().splitlines())-2,nc)
                again=export(plan,root/(code+'again'),aggregated=True)
                self.assertEqual(xyz.read_bytes(),next(again.rglob(xyz.name)).read_bytes())
                # Integração com resultados existentes, sem executar o planejador.
                existing=os.environ.get('GEOPRAXIS_EXISTING_PLAN')
                if existing:
                    native_plan=load_plan(existing,'GP-CASO-0001','telado-v1',fmt)
                    self.assertEqual(len(native_plan.cells),nc)
                    for a,b in zip(plan.vertices,native_plan.vertices):
                        self.assertEqual(a['id'],b['id'])
                        self.assertAlmostEqual(a['e'],b['e'],delta=.000002)
                        self.assertAlmostEqual(a['n'],b['n'],delta=.000002)
                    self.assertAlmostEqual(sum(p['area_m2'] for p in plan.cells),sum(p['area_m2'] for p in native_plan.cells))
