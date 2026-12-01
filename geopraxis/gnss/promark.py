"""Contrato de bytes do ProMark Field. A transformação é apenas horizontal."""
import csv
import io
from pathlib import Path

import pyproj
from pyproj import CRS, Transformer

from .common import ident, number, require, sha

HEADER_PATH = Path(__file__).parent / 'fixtures/cabecalho_promark.txt'
HEADER = b'\r\n'.join(HEADER_PATH.read_bytes().splitlines())
FIELDS = HEADER.decode('ascii').splitlines()[1].split(',')


class Horizontal:
    def __init__(self, crs):
        self.crs = CRS.from_user_input(crs)
        require(self.crs.is_projected and all(a.unit_name == 'metre' for a in self.crs.axis_info),
                'CRS de origem precisa ser projetado métrico.')
        self.tf = Transformer.from_crs(self.crs, 4674, always_xy=True, allow_ballpark=False)

    def xy(self, e, n):
        try:
            lon, lat = self.tf.transform(number(e), number(n), errcheck=True)
        except pyproj.exceptions.ProjError as exc:
            raise ValueError('Falha na transformação horizontal; confira CRS e coordenadas.') from exc
        require(math_bounds(lon, lat), 'Longitude/latitude fora dos limites do SIRGAS 2000.')
        area = self.crs.area_of_use
        if area:
            require(area.west-1e-7 <= lon <= area.east+1e-7 and
                    area.south-1e-7 <= lat <= area.north+1e-7,
                    'Ponto fora da área de uso do CRS; confira eixos e zona.')
        return lon, lat

    def provenance(self):
        try:
            op = self.tf.get_last_used_operation()
        except pyproj.exceptions.ProjError:
            op = self.tf
        return dict(source_crs=self.crs.to_string(), source_wkt=self.crs.to_wkt(),
                    target_crs='EPSG:4674', always_xy=True, operation=op.definition,
                    description=op.description, accuracy_m=op.accuracy,
                    pyproj=pyproj.__version__, proj=pyproj.proj_version_str,
                    header_sha256=sha(HEADER_PATH), vertical_transformation=False,
                    precision='8 casas XY e 3 Z são formatação, não acurácia.')


def math_bounds(lon, lat):
    return -180 <= number(lon) <= 180 and -90 <= number(lat) <= 90


def encode(points, horizontal, status, mode='XYZ', offset=0):
    require(status in ('PRELIMINAR', 'CONFERIDO', 'LIBERADO'), 'Estado não exportável.')
    require(mode in ('XY', 'XYZ'), 'Modo deve ser XY ou XYZ.')
    require(not (mode == 'XY' and status == 'LIBERADO'), 'XY legado não é produto operacional vertical.')
    rows, ids = [], set()
    prefix = 'PROJ' if status == 'LIBERADO' else 'PREL_NAO_EXEC'
    for p in points:
        pid = ident(p['id'])
        require(pid not in ids, f'ID duplicado: {pid}')
        ids.add(pid)
        lon, lat = horizontal.xy(p['e'], p['n'])
        z = 0.0 if mode == 'XY' else number(p['z']) + number(offset)
        surface = p.get('surface', 'final')
        marker = surface.upper()+'_' if status == 'LIBERADO' or surface != 'final' else ''
        desc = f'{prefix}_{marker}{"XY_Z_ZERO_" if mode == "XY" else ""}{p["kind"]}'
        if 'adjustment_cm' in p:
            require(mode == 'XYZ', 'Ajuste em cm exige XYZ; XY legado não orienta corte/aterro.')
            d = number(p['adjustment_cm'])
            direction = 'AT' if d > 0 else 'CT' if d < 0 else 'NV'
            desc = f'{prefix}_{direction}{abs(d):.1f}CM'+('_MISTA' if p.get('mixed') else '')
            if surface != 'final': desc += '_'+surface.upper()
        desc.encode('ascii')
        x, y, h = f'{lon:.8f}', f'{lat:.8f}', f'{z:.3f}'
        rows.append([pid, desc, x, y, h, y, x, h] + [''] * 21)
    require(bool(rows), 'Nenhum ponto selecionado.')
    buf = io.StringIO(newline='')
    csv.writer(buf, lineterminator='\r\n').writerows(rows)
    return HEADER + b'\r\n' + buf.getvalue().removesuffix('\r\n').encode('ascii')


def decode(path):
    data = Path(path).read_bytes()
    text = data.decode('ascii')
    require(text.splitlines()[:2] == HEADER.decode('ascii').splitlines(), 'Cabeçalho ProMark divergente.')
    rows = list(csv.DictReader(text.splitlines()[1:]))
    require(rows and all(None not in r and len(r) == 29 and all(v is not None for v in r.values()) for r in rows),
            'CSV ProMark precisa ter 29 colunas em todas as linhas.')
    require(len({r['Id'] for r in rows}) == len(rows), 'IDs duplicados no retorno.')
    return rows
