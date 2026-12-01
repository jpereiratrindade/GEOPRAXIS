"""Adapta um único formato/cenário sem modificar o planejamento."""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from pyproj import CRS, Transformer
import rasterio

from .common import fingerprint, ident, number, read_csv, read_json, require, sha


@dataclass
class Plan:
    identity: dict
    plots: dict
    cells: list
    vertices: list
    polygons: dict
    sources: dict
    source_paths: dict
    crs: str
    grid: float
    terrain: str | None = None

    @property
    def digest(self):
        return fingerprint(dict(identity=self.identity, sources=self.sources, crs=self.crs,
                                grid=self.grid, vertices=self.vertices, cells=self.cells))


def load_plan(source, case, version, fmt, scenario='independente', package=False, terrain=None, movement_source=None):
    for value in (case, version, fmt, scenario):
        ident(value)
    root = Path(source).resolve()
    paths = {}
    if package:
        require(scenario == 'independente', 'Pacote de campo contém somente independente.')
        paths = {k: root / v for k, v in {
            'plots': f'{fmt}_quadros.csv', 'cells': f'{fmt}_celulas_madal.csv',
            'vertices': 'pontos_locacao_UTM.csv'}.items()}
        crs, grid = 'EPSG:32721', .8
    else:
        paths['parameters'] = root / 'parametros.json'
        meta = read_json(paths['parameters'])
        crs, grid = meta['crs'], number(meta['blade_m'])
        folder = root / fmt / scenario
        paths.update({k: folder / v for k, v in {
            'plots': 'quadros.csv', 'cells': 'celulas_madal.csv', 'geometry': 'quadros.geojson',
            'strips': 'faixas_madal.csv'}.items()})
    require(grid > 0, 'Malha de origem inválida.')
    require(CRS(crs).is_projected, 'CRS métrico obrigatório.')
    plots = {}
    for r in read_csv(paths['plots']):
        q = ident(r['quadro'])
        require(q not in plots, 'Quadro duplicado.')
        for k in ('cota_projetada_m', 'area_m2', 'centro_x_m', 'centro_y_m', 'corte_m3', 'aterro_m3'):
            r[k] = number(r[k])
        require(r['area_m2'] > 0 and r['corte_m3'] >= 0 and r['aterro_m3'] >= 0, 'Área/volumes inválidos.')
        plots[q] = r
    require(bool(plots), 'Planejamento vazio.')
    vertices, polygons = [], {}
    def point(pid, q, kind, e, n, strip=None, cell=None, area=0):
        return dict(id=ident(pid), quadro=q, kind=kind, e=number(e), n=number(n),
                    z=plots[q]['cota_projetada_m'], faixa=strip, celula=cell, area_m2=area)
    if package:
        for r in read_csv(paths['vertices']):
            if r['formato'] != fmt:
                continue
            q = r['quadro']; require(q in plots, 'Vértice sem quadro.')
            require(abs(number(r['cota_projetada_independente_m'])-plots[q]['cota_projetada_m']) < 1e-5,
                    'Cota do vértice diverge do cenário.')
            label = 'M' if r['ponto'] == 'CENTRO' else r['ponto']
            require(label in 'ABCDM' and len(label) == 1, 'Tipo de vértice inválido.')
            vertices.append(point(q+label, q, 'CENTRO' if label == 'M' else 'VERT_'+label, r['E_m'], r['N_m']))
    else:
        tf = Transformer.from_crs(4326, crs, always_xy=True)
        seen = set()
        for f in read_json(paths['geometry'])['features']:
            q = f['properties']['quadro']; require(q in plots and q not in seen, 'Geometria duplicada/desconhecida.')
            seen.add(q)
            require(f['geometry']['type'] == 'Polygon', 'Quadro deve ser polígono.')
            require(abs(number(f['properties']['cota_projetada_m'])-plots[q]['cota_projetada_m']) < 1e-7,
                    'Geometria de outro cenário.')
            ring = f['geometry']['coordinates'][0]
            require(len(ring) == 5 and ring[0] == ring[-1], 'Quadro deve ter quatro vértices.')
            for label, xy in zip('ABCD', ring):
                vertices.append(point(q+label, q, 'VERT_'+label, *tf.transform(*xy, errcheck=True)))
            r = plots[q]
            vertices.append(point(q+'M', q, 'CENTRO', r['centro_x_m'], r['centro_y_m']))
        require(seen == set(plots), 'Faltam polígonos.')
    for q, plot in plots.items():
        vs = [p for p in vertices if p['quadro'] == q]
        require({p['id'] for p in vs} == {q+k for k in 'ABCDM'} and len(vs) == 5, 'Quadro sem ABCDM únicos.')
        poly = np.array([[next(p for p in vs if p['id'] == q+k)[axis] for axis in ('e','n')] for k in 'ABCD'])
        polygons[q] = poly.tolist()
        edges = np.roll(poly, -1, axis=0)-poly
        dims = sorted(number(v) for v in fmt.split('x'))
        require(len(dims) == 2 and np.allclose(sorted(np.linalg.norm(edges, axis=1)), sorted(dims*2), atol=.002, rtol=0),
                'Dimensões do quadro divergem do formato.')
        center = np.array([plot['centro_x_m'], plot['centro_y_m']])
        middle = next(p for p in vs if p['id'] == q+'M')
        require(np.linalg.norm(center-np.array([middle['e'],middle['n']])) < .002, 'Ponto M divergente do centro.')
        require(np.linalg.norm(center-poly.mean(axis=0)) < .002, 'Centro divergente da geometria.')
        require(abs(float(np.dot(edges[0],edges[1]))) < .02, 'Quadro não retangular.')
        require(abs(edges[0,0]*edges[1,1]-edges[0,1]*edges[1,0]) > 0, 'Polígono degenerado.')
        require(abs(np.linalg.norm(edges[0])*np.linalg.norm(edges[1])-plot['area_m2']) < .02, 'Área divergente.')
    cells, ids = [], set()
    totals = {q: [0., 0., 0.] for q in plots}
    for r in read_csv(paths['cells']):
        q = r['quadro']; require(q in plots, 'Célula sem quadro.')
        strip, cell = int(r['faixa']), int(r['celula'])
        require(strip > 0 and cell > 0, 'Faixa/célula inválida.')
        pid = f'{q}F{strip:02d}C{cell:02d}'
        require(pid not in ids, 'Célula duplicada.'); ids.add(pid)
        require(abs(number(r['cota_projetada_m'])-plots[q]['cota_projetada_m']) < 1e-8, 'Células misturam cotas/cenários.')
        area = number(r['area_m2'])
        require(0 < area <= grid*grid+1e-7, 'Célula residual/área inválida.')
        p = point(pid,q,'MALHA',r['x_utm_m'],r['y_utm_m'],strip,cell,area)
        require(inside((p['e'],p['n']), polygons[q]), 'Centro de célula fora do quadro.')
        for i, k in enumerate(('area_m2','corte_m3','aterro_m3')):
            v = number(r[k]); require(v >= 0, 'Volume negativo.'); totals[q][i] += v
        p['terrain_mean'] = number(r['cota_atual_media_m'])
        p['cut_m3'],p['fill_m3'] = number(r['corte_m3']),number(r['aterro_m3'])
        cells.append(p)
    for q, total in totals.items():
        require(all(abs(total[i]-plots[q][k]) < 1e-4 for i,k in enumerate(('area_m2','corte_m3','aterro_m3'))),
                f'Áreas ou volumes de origem inconsistentes em {q}.')
    if terrain:
        paths['terrain'] = Path(terrain).resolve()
        with rasterio.open(terrain) as src:
            require(src.crs == CRS(crs), 'CRS do terreno diverge do planejamento.')
    if movement_source:
        from .movement import reference_points
        paths.update(reference_points(movement_source,fmt,scenario,vertices,cells))
    sources = {k: sha(p) for k,p in paths.items()}
    return Plan(dict(case=case, version=version, formato=fmt, cenario=scenario), plots, cells,
                sorted(vertices,key=lambda p:p['id']), polygons, sources,
                {k:str(p) for k,p in paths.items()}, crs, grid, str(terrain) if terrain else None)


def inside(xy, polygon):
    p, poly = np.asarray(xy), np.asarray(polygon)
    edge = np.roll(poly,-1,axis=0)-poly
    delta = p-poly
    cross = edge[:,0]*delta[:,1]-edge[:,1]*delta[:,0]
    return bool(np.all(cross >= -1e-6) or np.all(cross <= 1e-6))


def select_points(plan, grid=None, quadro=None, faixa=None):
    # Grades menores não são recriadas: agrega células existentes com peso de área.
    spacing = plan.grid if grid is None else number(grid)
    ratio = spacing/plan.grid
    require(ratio >= 1 and abs(ratio-round(ratio)) < 1e-8, 'Malha deve ser múltiplo inteiro da malha existente; não inventar centros.')
    require(quadro is None or quadro in plan.plots, 'Quadro desconhecido.')
    require(faixa is None or int(faixa) > 0, 'Faixa inválida.')
    factor = round(ratio)
    groups = {}
    for p in plan.cells:
        if quadro and p['quadro'] != quadro: continue
        key = (p['quadro'], (p['faixa']-1)//factor+1, (p['celula']-1)//factor+1)
        groups.setdefault(key, []).append(p)
    require(bool(groups), 'Seleção sem células.')
    cells = []
    for (q,f,c), ps in sorted(groups.items()):
        if faixa and f != int(faixa): continue
        p = dict(ps[0]); area = sum(v['area_m2'] for v in ps)
        for k in ('e','n','terrain_mean'):
            p[k] = sum(v[k]*v['area_m2'] for v in ps)/area
        p['cut_m3']=sum(v['cut_m3'] for v in ps)
        p['fill_m3']=sum(v['fill_m3'] for v in ps)
        if factor > 1:
            for k in ('terrain_center','adjustment_cm','adjustment_reference'):
                p.pop(k,None)
        p.update(id=f'{q}F{f:02d}C{c:02d}',faixa=f,celula=c,area_m2=area)
        cells.append(p)
    require(bool(cells), 'Faixa sem células na malha selecionada.')
    vertices = [dict(p) for p in plan.vertices if not quadro or p['quadro'] == quadro]
    return vertices, cells


def terrain_samples(plan, points):
    require(plan.terrain, 'Decapeamento exige raster de terreno pontual validado; médias de célula não substituem terreno.')
    with rasterio.open(plan.terrain) as src:
        for p in points:
            row,col=src.index(p['e'],p['n'])
            require(0 <= row < src.height and 0 <= col < src.width, 'Ponto fora da cobertura do terreno.')
        values = list(src.sample([(p['e'],p['n']) for p in points], masked=True))
    result = []
    for v in values:
        require(not np.ma.is_masked(v[0]) and np.isfinite(v[0]), 'NoData no terreno; forneça cobertura válida inclusive nas bordas.')
        result.append(float(v[0]))
    return result
