"""Estimativas iniciais pontuais; não são leituras GNSS nem instruções atuais."""
from pathlib import Path

from .adapter import terrain_samples
from .common import number, read_csv, require


def reference_points(folder, fmt, scenario, vertices, cells):
    """Valida tabelas de referência em relação à geometria/cotas carregadas."""
    require(scenario == 'independente', 'Referências CM fornecidas são somente do cenário independente.')
    folder = Path(folder)/fmt
    paths = dict(movement_vertices=folder/'VERTICES_CENTROS.csv',
                 movement_cells=folder/'MOVIMENTACAO_CELULAS.csv')
    specifications = [
        (vertices, read_csv(paths['movement_vertices']), 'E_m_EPSG32721', 'N_m_EPSG32721',
         'cota_projetada_DSM_m_nao_validada', 'cota_DSM_pontual_m', 'ajuste_DSM_estimado_cm_positivo_aterro'),
        (cells, read_csv(paths['movement_cells']), 'E_UTM_m', 'N_UTM_m',
         'projeto_DSM_m', 'DSM_centro_m', 'ajuste_centro_cm')]
    for points, rows, e, n, z, terrain, delta in specifications:
        indexed = {r['ID']:r for r in rows}
        require(len(indexed) == len(rows) and set(indexed) == {p['id'] for p in points},
                'Referências CM têm IDs duplicados, ausentes ou de outro arranjo.')
        for p in points:
            r=indexed[p['id']]
            require(abs(number(r[e])-p['e']) <= .00051 and abs(number(r[n])-p['n']) <= .00051,
                    f'Coordenadas CM divergentes: {p["id"]}.')
            require(abs(number(r[z])-p['z']) <= .00051, f'Cota CM de outro cenário: {p["id"]}.')
            d=number(r[delta]); ground=number(r[terrain])
            require(abs(d-100*(p['z']-ground)) <= .11, f'Ajuste CM não corresponde à cota pontual: {p["id"]}.')
            if p['kind']=='MALHA':
                require(r['quadro']==p['quadro'] and int(r['faixa'])==p['faixa'] and int(r['celula'])==p['celula'], 'Identidade CM divergente.')
                require(abs(number(r['DSM_media_m'])-p['terrain_mean']) <= .000001, 'Média da célula divergente.')
                require(abs(number(r['area_m2'])-p['area_m2']) <= 1e-7, 'Área CM divergente.')
                for key,column in (('cut_m3','corte_m3'),('fill_m3','aterro_m3')):
                    require(abs(number(r[column])-p[key]) <= 1e-8, 'Volumes CM divergentes.')
                require((r['classe']=='MISTA') == (p['cut_m3']>0 and p['fill_m3']>0), 'Classe MISTA divergente dos volumes.')
            p.update(terrain_center=ground,adjustment_cm=d,adjustment_reference='POINT_TABLE_DSM_INITIAL')
    return paths


def annotate(plan, vertices, cells, surface):
    require(surface['type']=='final', 'Ajustes CM/MISTA são suportados para o nivelamento final; outros produtos exigem avaliação própria de corte/aterro.')
    points=vertices+cells
    # Tabelas são do final original; para outros produtos, amostra novamente o terreno.
    table_usable=surface['type']=='final' and all('adjustment_cm' in p for p in points)
    if not table_usable:
        require(plan.terrain, 'Ajuste pontual/ALL exige --terrain ou --movement-source; médias de célula não substituem o centro.')
        terrain=terrain_samples(plan,points)
        for p,z in zip(points,terrain):
            p.update(terrain_center=z,adjustment_cm=100*(p['z']-z),adjustment_reference='RASTER_POINT_INITIAL')
    for p in points:
        number(p['adjustment_cm'])
        p['mixed']=p['kind']=='MALHA' and p.get('cut_m3',0)>0 and p.get('fill_m3',0)>0
    return vertices,cells
