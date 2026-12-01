"""CSV do GEOPRAXIS como camadas espaciais; sem inventar limites a partir de centros."""
import csv
import io
import json
from pathlib import Path
import re

from pyproj import CRS
from shapely.geometry import Polygon, mapping, shape

from .gnss.common import number, require, sha
from .gnss.promark import decode


def csv_layer(path, crs_override=None, csv_format=None):
    path=Path(path)
    text=path.read_text(encoding='utf-8-sig')
    sources={str(path.resolve()):sha(path)}
    native=text.startswith('COMPD_CS[')
    if native:
        rows=decode(path)
        crs=CRS(4674)
        fields=('X','Y')
    else:
        rows=list(csv.DictReader(io.StringIO(text)))
        require(bool(rows),'CSV vazio.')
        require(all(None not in r and all(v is not None for v in r.values()) for r in rows),'CSV com quantidade de colunas inconsistente.')
        formats={r['formato'] for r in rows if r.get('formato')}
        if len(formats)>1:
            require(csv_format in formats,'CSV contém alternativas sobrepostas: informe o arranjo do CSV (por exemplo, 18x18 ou 15x22).')
            rows=[r for r in rows if r.get('formato')==csv_format]
        elif csv_format and formats:
            require(csv_format in formats,'Arranjo não encontrado no CSV.')
        keys=set(rows[0])
        candidates=[(('longitude_EPSG4674','latitude_EPSG4674'),4674),
                    (('E_m_EPSG32721','N_m_EPSG32721'),32721),
                    (('longitude','latitude'),4326),
                    (('x_utm_m','y_utm_m'),None),(('centro_x_m','centro_y_m'),None),
                    (('x_centro_m','y_centro_m'),None),(('center_e_m','center_n_m'),None),(('E_UTM_m','N_UTM_m'),None),
                    (('E_m','N_m'),None),(('e','n'),None),(('X','Y'),None)]
        if crs_override and CRS.from_user_input(crs_override).is_projected:
            candidates=sorted(candidates,key=lambda item: item[0][0] in ('longitude_EPSG4674','longitude'))
        fields,declared=next(((pair,crs) for pair,crs in candidates if set(pair)<=keys),(None,None))
        require(fields,'CSV sem coordenadas reconhecidas. Tabelas de comparação/volumes sem coordenadas não são camadas espaciais.')
        inferred=None
        if 'crs' in rows[0] and not declared:
            row_crss={r['crs'] for r in rows}
            require(len(row_crss)==1 and bool(next(iter(row_crss))),'CSV tem CRS ausente ou inconsistente entre pontos.')
            inferred=next(iter(row_crss))
        if not declared and not inferred and not crs_override:
            for parent in list(path.parents)[:4]:
                meta=parent/'parametros.json'
                if meta.is_file():
                    inferred=json.loads(meta.read_text()).get('crs')
                    sources[str(meta.resolve())]=sha(meta)
                    break
        require(crs_override or declared or inferred,'CSV métrico sem CRS: informe o CRS de origem, por exemplo EPSG:32721.')
        crs=CRS.from_user_input(crs_override or declared or inferred)
    require(len(rows)<=10000,'CSV excede 10.000 pontos para visualização.')
    fs=[];seen=set();vertices={}
    for i,r in enumerate(rows):
        q=r.get('quadro','')
        pid=r.get('Id') or r.get('ID') or r.get('id')
        if not pid and q:
            pid=q
            if r.get('faixa'):pid+=f'F{int(r["faixa"]):02d}'
            if r.get('celula'):pid+=f'C{int(r["celula"]):02d}'
            if r.get('ponto'):pid+='M' if r['ponto']=='CENTRO' else r['ponto']
        pid=str(pid or f'P{i+1:05d}')
        require(pid not in seen,f'ID duplicado no CSV: {pid}. Separe alternativas/campanhas.')
        seen.add(pid)
        x,y=number(r[fields[0]]),number(r[fields[1]])
        if crs.is_geographic:require(-180 <= x <= 180 and -90 <= y <= 90,'Eixos/limites geográficos inválidos no CSV.')
        record_type='FIELD_RECORD_UNVALIDATED' if (native and any(r[k] for k in list(r)[8:])) or (not native and any(r.get(k) for k in ('Status','status','solution','cota_GNSS_solo_m'))) else 'PROJECTED_REFERENCE' if native else 'CSV_REFERENCE_UNVALIDATED'
        props=dict(r,csv_id=pid,csv_record_type=record_type,csv_geometry='POINT',csv_source=str(path.name))
        fs.append(dict(type='Feature',id=pid,geometry=dict(type='Point',coordinates=[x,y]),properties=props))
        match=re.fullmatch(r'(Q\d+)([ABCDM])',pid)
        if match and record_type!='FIELD_RECORD_UNVALIDATED':
            vertices.setdefault(match[1],{})[match[2]]=fs[-1]
    # Só recupera perímetro quando os quatro vértices estão explicitamente presentes.
    for q,vs in vertices.items():
        if not set('ABCD')<=set(vs):continue
        poly=Polygon([vs[k]['geometry']['coordinates'] for k in 'ABCD'])
        require(poly.is_valid and not poly.is_empty and poly.area>0,f'Vértices ABCD inválidos para {q}.')
        fs.append(dict(type='Feature',id='QUADRO_'+q,geometry=mapping(poly),properties=dict(
            quadro=q,csv_geometry='EXPLICIT_VERTICES',csv_record_type=vs['A']['properties']['csv_record_type'],
            reference_ids=[vs[k]['id'] for k in 'ABCD'],csv_coordinate_rounding_m=.001 if native else 0.,csv_source=path.name)))
    # quadros.csv registra centros; a geometria só é usada se houver o GeoJSON associado e consistente.
    is_draft=fields==('center_e_m','center_n_m') and path.name=='resumo.csv'
    companion=path.with_name('geometrias.geojson' if is_draft else 'quadros.geojson')
    if (fields==('centro_x_m','centro_y_m') or is_draft) and companion.is_file():
        from pyproj import Transformer
        from .spatial import geometry_transform
        tf=Transformer.from_crs(4326,crs,always_xy=True)
        geoms=json.loads(companion.read_text())['features']
        key=lambda f:str(f['id'] if is_draft else f['properties']['quadro'])
        indexed={key(f):f for f in geoms}
        row_key='id' if is_draft else 'quadro'
        require(len(indexed)==len(geoms),'GeoJSON associado contém IDs duplicados.')
        require(set(indexed)=={r[row_key] for r in rows},'CSV diverge dos IDs do GeoJSON associado.')
        for r in rows:
            q=r[row_key];f=indexed[q]
            p=shape(f['geometry'])
            geom=geometry_transform(tf.transform,p)
            cx,cy=geom.centroid.x,geom.centroid.y
            require(abs(cx-number(r[fields[0]]))<.02 and abs(cy-number(r[fields[1]]))<.02,'Centro do CSV diverge do GeoJSON associado.')
            if r.get('cota_projetada_m') is not None:
                require(abs(number(r['cota_projetada_m'])-number(f['properties']['cota_projetada_m']))<1e-7,'Cota do CSV diverge do GeoJSON associado.')
            fs.append(dict(type='Feature',id='QUADRO_'+q,geometry=mapping(geom),properties=dict(r,csv_geometry='ASSOCIATED_GEOJSON',csv_source=path.name)))
        sources[str(companion.resolve())]=sha(companion)
    return fs,crs,sources
