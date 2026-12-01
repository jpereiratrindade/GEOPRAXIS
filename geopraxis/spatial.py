"""Leitura de vetores e ensaios geométricos sobre rasters, sempre como rascunhos."""
import csv
from datetime import date, datetime
import json
import math
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4
import zipfile

import numpy as np
from pyproj import CRS, Transformer
import rasterio
from rasterio.features import geometry_mask
from rasterio.windows import Window
import shapefile
from shapely import affinity
from shapely.geometry import mapping, shape, box
from shapely import transform as shapely_transform
from shapely.validation import explain_validity

from .gnss.common import number, require, sha, utc, write_new

MAX_FEATURES = 200
MAX_PIXELS = 2_500_000
SIDE_EXTENSIONS = {'.shp', '.shx', '.dbf', '.prj', '.cpg'}


def geometry_transform(fn, geom):
    # Shapely 2 aceita um array Nx2; geometrias de edição são horizontais.
    return shapely_transform(geom, lambda xy: np.column_stack(fn(xy[:,0],xy[:,1])[:2]))


def json_value(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {str(k): json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    return value


def unpack_shapes(path, output):
    """Extrai somente componentes vetoriais, com limites antes de descompactar."""
    with zipfile.ZipFile(path) as z:
        entries = z.infolist()
        require(len(entries) <= 100, 'ZIP com arquivos demais; envie um shapefile por pacote.')
        require(sum(e.file_size for e in entries) <= 256*1024*1024, 'ZIP excede 256 MiB descompactados.')
        for entry in entries:
            p = Path(entry.filename.replace('\\', '/'))
            require(not p.is_absolute() and '..' not in p.parts, 'Caminho inválido no ZIP.')
            require((entry.external_attr >> 16) & 0o170000 != 0o120000, 'Links não são permitidos no ZIP.')
            if entry.is_dir() or p.suffix.lower() not in SIDE_EXTENSIONS:
                continue
            dest = Path(output)/p
            dest.parent.mkdir(parents=True, exist_ok=True)
            require(not dest.exists(), 'Componentes repetidos no ZIP.')
            with z.open(entry) as source, dest.open('xb') as target:
                shutil.copyfileobj(source, target)
    shapes = list(Path(output).rglob('*'))
    shapes = [p for p in shapes if p.suffix.lower() == '.shp']
    require(len(shapes) == 1, 'O ZIP precisa conter exatamente um .shp com seus componentes.')
    return shapes[0]


def load_vector(path, crs_override=None, csv_format=None):
    path = Path(path).resolve()
    if path.suffix.lower() == '.zip':
        with tempfile.TemporaryDirectory(prefix='geopraxis-shape-') as tmp:
            result = load_vector(unpack_shapes(path, tmp), crs_override)
        result.update(name=path.name, sources={str(path): sha(path)})
        return result
    if path.suffix.lower() == '.csv':
        from .csv_layers import csv_layer
        fs,crs,sources=csv_layer(path,crs_override,csv_format)
    elif path.suffix.lower() == '.geojson':
        raw = json.loads(path.read_text())
        old_crs = raw.get('crs', {}).get('properties', {}).get('name')
        crs = CRS.from_user_input(crs_override or old_crs or 4326)
        fs = raw['features'] if raw['type'] == 'FeatureCollection' else [raw] if raw['type'] == 'Feature' else [dict(geometry=raw, properties={})]
        sources = {str(path): sha(path)}
    else:
        require(path.suffix.lower() == '.shp', 'Vetor deve ser GeoJSON, shapefile ou ZIP de shapefile.')
        siblings = {p.suffix.lower(): p for p in path.parent.iterdir() if p.stem == path.stem}
        require(all(ext in siblings for ext in ('.shp', '.shx', '.dbf')), 'Shapefile exige .shp, .shx e .dbf juntos.')
        require(crs_override or '.prj' in siblings, 'Shapefile sem .prj: informe explicitamente o CRS de origem.')
        crs = CRS.from_user_input(crs_override or siblings['.prj'].read_text())
        encoding = siblings['.cpg'].read_text().strip() if '.cpg' in siblings else 'utf-8'
        if encoding == '65001': encoding = 'utf-8'
        if encoding.isdigit(): encoding = 'cp'+encoding
        import codecs
        try: codecs.lookup(encoding)
        except LookupError as exc: raise ValueError('Codificação inválida no .cpg do shapefile.') from exc
        with shapefile.Reader(shp=str(path), shx=str(siblings['.shx']), dbf=str(siblings['.dbf']), encoding=encoding) as reader:
            require(len(reader) <= 10000, 'Vetor excede 10.000 feições para visualização.')
            fs = [dict(type='Feature', geometry=r.shape.__geo_interface__, properties=r.record.as_dict())
                  for r in reader.iterShapeRecords() if r.shape.shapeType != shapefile.NULL]
        sources = {str(p): sha(p) for ext, p in siblings.items() if ext in SIDE_EXTENSIONS}
    require(len(fs) <= 10500, 'Vetor excede 10.000 feições para visualização.')
    tf = Transformer.from_crs(crs, 4326, always_xy=True)
    result = []
    for i, f in enumerate(fs):
        if not f.get('geometry'): continue
        geom = geometry_transform(tf.transform, shape(f['geometry']))
        require(not geom.is_empty and all(math.isfinite(v) for v in geom.bounds), 'Geometria vazia ou coordenadas inválidas.')
        require(-180 <= geom.bounds[0] <= geom.bounds[2] <= 180 and -85.05 <= geom.bounds[1] <= geom.bounds[3] <= 85.05,
                'Vetor fora dos limites do mapa; confira o CRS.')
        result.append(dict(type='Feature', id=f.get('id', i+1), geometry=mapping(geom), properties=json_value(f.get('properties') or {})))
    return dict(kind='vector', name=path.name, crs=crs.to_string(), sources=sources,
                data=dict(type='FeatureCollection', features=result))


def metric_source(path):
    src = rasterio.open(path)
    if not src.crs or not src.crs.is_projected or src.crs.linear_units.lower() not in ('metre', 'meter', 'm'):
        src.close()
        raise ValueError('A edição precisa de raster em CRS projetado métrico.')
    return src


def projected_geometry(feature, crs):
    geom = shape(feature['geometry'])
    require(geom.geom_type == 'Polygon', 'Edição aceita polígonos simples; separe multipolígonos primeiro.')
    require(not geom.is_empty and geom.is_valid, 'Polígono inválido: '+explain_validity(geom))
    require(len(geom.exterior.coords) <= 1000 and len(geom.interiors) <= 100, 'Polígono complexo demais para edição interativa.')
    bounds=geom.bounds
    require(all(math.isfinite(v) for v in bounds) and -180 <= bounds[0] <= bounds[2] <= 180 and -85 <= bounds[1] <= bounds[3] <= 85,
            'Coordenadas WGS84 inválidas.')
    tf = Transformer.from_crs(4326, crs, always_xy=True)
    geom = geometry_transform(tf.transform, geom)
    require(geom.is_valid and geom.area > .01, 'Polígono degenerado ou pequeno demais.')
    return geom


def dimensions(geom):
    local=affinity.translate(geom,-geom.centroid.x,-geom.centroid.y)
    rectangle=local.minimum_rotated_rectangle
    is_rectangle=len(local.exterior.coords)==5 and not local.interiors and local.symmetric_difference(rectangle).area < max(1e-5,local.area*1e-4)
    p = np.asarray((local if is_rectangle else rectangle).exterior.coords)[:4]
    delta = p[1]-p[0]
    return float(np.linalg.norm(delta)), float(np.linalg.norm(p[2]-p[1])), math.degrees(math.atan2(delta[1], delta[0]))


def transform_feature(feature, crs, options):
    geom = projected_geometry(feature, crs)
    center = geom.centroid
    width, height, angle = dimensions(geom)
    # Orientação/dimensões vêm do retângulo envolvente, no CRS métrico do raster.
    new_width, new_height = number(options.get('width_m', width)), number(options.get('height_m', height))
    require(.1 <= new_width <= 10000 and .1 <= new_height <= 10000, 'Dimensões devem estar entre 0,1 e 10.000 m.')
    rotated = affinity.rotate(geom, -angle, origin=center)
    rotated = affinity.scale(rotated, xfact=new_width/width, yfact=new_height/height, origin=center)
    new_angle = number(options.get('angle_deg', angle))
    geom = affinity.rotate(rotated, new_angle, origin=center)
    if 'center_map' in options or 'delta_map' in options:
        if 'delta_map' in options:
            tf=Transformer.from_crs(crs,3857,always_xy=True)
            cx,cy=tf.transform(center.x,center.y)
            dx,dy=options['delta_map']
            x,y=cx+number(dx),cy+number(dy)
        else:
            x, y = options['center_map']
        tf = Transformer.from_crs(3857, crs, always_xy=True)
        e, n = tf.transform(number(x), number(y), errcheck=True)
        geom = affinity.translate(geom, e-center.x, n-center.y)
    else:
        geom = affinity.translate(geom, number(options.get('east_m', 0)), number(options.get('north_m', 0)))
    out = dict(feature)
    tf = Transformer.from_crs(crs, 4326, always_xy=True)
    out['geometry'] = mapping(geometry_transform(tf.transform, geom))
    return out


def evaluate(path, features, gap=0, level_mode='balanced', cell_m=.2):
    require(isinstance(features, list) and 0 < len(features) <= MAX_FEATURES, 'Selecione de 1 a 200 polígonos.')
    cell_m=number(cell_m)
    require(.05 <= cell_m <= 5, 'Resolução de avaliação deve estar entre 0,05 e 5 m.')
    gap = number(gap)
    require(0 <= gap <= 100, 'Distância mínima deve estar entre 0 e 100 m.')
    require(level_mode in ('balanced', 'specified'), 'Modo de cota inválido.')
    ids = [str(f.get('id', '')) for f in features]
    require(all(ids) and len(set(ids)) == len(ids), 'Polígonos precisam ter IDs únicos.')
    with metric_source(path) as src:
        geoms = [projected_geometry(f, src.crs) for f in features]
        records = []
        total_pixels = 0
        for f, geom in zip(features, geoms):
            width, height, angle = dimensions(geom)
            record = dict(id=str(f['id']), crs=str(src.crs), area_m2=geom.area, width_m=width, height_m=height,
                          angle_deg=angle, center_e_m=geom.centroid.x, center_n_m=geom.centroid.y,
                          issues=[], warnings=[], minimum_distance_m=None, level_m=None, cut_m3=None, fill_m3=None, sampled_area_m2=0.)
            if not box(*src.bounds).buffer(1e-7).covers(geom): record['issues'].append('FORA_DO_RASTER')
            # Janela conservadora funciona inclusive em grades rotacionadas.
            pixel_geom = geometry_transform(lambda x,y,z=None: (~src.transform)*(x,y), geom)
            if not box(0,0,src.width,src.height).buffer(1e-7).covers(pixel_geom) and 'FORA_DO_RASTER' not in record['issues']:
                record['issues'].append('FORA_DO_RASTER')
            left,bottom,right,top = pixel_geom.bounds
            c0=max(0, math.floor(left)); r0=max(0, math.floor(bottom))
            c1=min(src.width, math.ceil(right)); r1=min(src.height, math.ceil(top))
            if c1 > c0 and r1 > r0:
                window=Window(c0,r0,c1-c0,r1-r0)
                width=max(1,math.ceil(window.width*src.res[0]/cell_m))
                height=max(1,math.ceil(window.height*src.res[1]/cell_m))
                total_pixels += width*height
                require(total_pixels <= MAX_PIXELS, 'Área de avaliação grande demais; use um raster de menor resolução ou menos polígonos.')
                arr=src.read(1,window=window,out_shape=(height,width),resampling=rasterio.enums.Resampling.bilinear,masked=True).astype('float64')
                sample_transform=src.window_transform(window)*rasterio.Affine.scale(window.width/width,window.height/height)
                inside=geometry_mask([mapping(geom)],arr.shape,sample_transform,invert=True)
                good=inside & ~np.ma.getmaskarray(arr) & np.isfinite(arr.data)
                if np.any(inside & ~good): record['issues'].append('NODATA')
                values=arr.data[good]
                pixel_area=abs(sample_transform.a*sample_transform.e-sample_transform.b*sample_transform.d)
                record['sampled_area_m2']=float(good.sum()*pixel_area)
                if values.size:
                    if level_mode=='specified':
                        requested=f.get('properties',{}).get('editor_requested_level_m')
                        require(requested is not None and str(requested).strip(),f'Defina a cota manual do quadro {f["id"]}.')
                        level=number(requested)
                    else:
                        level=float(values.mean())
                    record.update(level_m=level,terrain_mean_m=float(values.mean()),
                                  cut_m3=float(np.maximum(values-level,0).sum()*pixel_area),
                                  fill_m3=float(np.maximum(level-values,0).sum()*pixel_area))
                else: record['issues'].append('SEM_PIXELS_VALIDOS')
            else: record['issues'].append('SEM_PIXELS_VALIDOS')
            records.append(record)
        def rounding(feature):
            props=feature.get('properties',{})
            for _ in range(8):
                if 'csv_coordinate_rounding_m' in props:
                    return max(0.,min(.001,number(props['csv_coordinate_rounding_m'])))
                props=props.get('source_properties',{})
            return 0.
        for i, a in enumerate(geoms):
            for j in range(i):
                b=geoms[j]
                distance=a.distance(b)
                for k in (i,j):
                    old=records[k]['minimum_distance_m']
                    records[k]['minimum_distance_m']=distance if old is None else min(old,distance)
                issue='SOBREPOSICAO' if a.intersection(b).area > 1e-6 else None
                if not issue and distance+1e-7 < gap:
                    # O formato nativo tem 8 casas em graus: até 1 mm por vértice.
                    # É incerteza de arredondamento do arquivo, não tolerância de campo.
                    budget=rounding(features[i])+rounding(features[j])
                    if budget and distance+budget+1e-7 >= gap:
                        records[i]['warnings'].append('CORREDOR_NO_LIMITE_DO_CSV')
                        records[j]['warnings'].append('CORREDOR_NO_LIMITE_DO_CSV')
                    else: issue='CORREDOR_INSUFICIENTE'
                if issue:
                    records[i]['issues'].append(issue);records[j]['issues'].append(issue)
        for r in records:
            r['issues']=sorted(set(r['issues']));r['warnings']=sorted(set(r['warnings']))
            r['state']='CONFLITO' if r['issues'] else 'RESSALVA' if r['warnings'] else 'PRELIMINAR'
        valid=all(not r['issues'] for r in records)
        return dict(crs=str(src.crs),status='PRELIMINAR_NAO_LIBERADO',valid_geometry=valid,features=records,
                    totals=dict(area_m2=sum(g.area for g in geoms),
                                cut_m3=sum(r['cut_m3'] for r in records) if valid else None,
                                fill_m3=sum(r['fill_m3'] for r in records) if valid else None),
                    cell_m=cell_m,method='Pixel center on resampled work grid; boundary areas and volumes approximate.',
                    warning='Rascunho sem liberação GNSS. Sem taludes, drenagem ou projeto executivo; cotas e volumes recalculados pela geometria atual.')


def save_draft(base, path, features, gap, level_mode, parents, cell_m=.2):
    original_raster_hash=sha(path)
    evaluation=evaluate(path,features,gap,level_mode,cell_m)
    require(sha(path)==original_raster_hash,'DSM alterado durante a avaliação; repita.')
    draft_id=uuid4().hex
    folder=Path(base)/'campo_local'/'rascunhos'/draft_id
    sources={str(Path(path).resolve()):original_raster_hash}
    for parent in parents:
        sources.update(parent['sources'])
    collection=dict(type='FeatureCollection',features=[])
    for f,r in zip(features,evaluation['features']):
        # Propriedades antigas são proveniência, nunca aprovação/cotas/volumes vigentes.
        collection['features'].append(dict(type='Feature',id=f['id'],geometry=f['geometry'],properties=dict(
            editor_id=str(f['id']),editor_state=r['state'],editor_level_m=r['level_m'],
            editor_area_m2=r['area_m2'],editor_cut_m3=r['cut_m3'],editor_fill_m3=r['fill_m3'],
            source_properties=f.get('properties',{}),release_status='PRELIMINAR_NAO_LIBERADO')))
    folder.mkdir(parents=True)
    try:
        write_new(folder/'geometrias.geojson',collection)
        write_new(folder/'avaliacao.json',evaluation)
        with (folder/'resumo.csv').open('x',newline='') as out:
            fields=['id','state','crs','center_e_m','center_n_m','area_m2','sampled_area_m2','level_m','cut_m3','fill_m3','minimum_distance_m','issues','warnings']
            writer=csv.DictWriter(out,fieldnames=fields,extrasaction='ignore');writer.writeheader();writer.writerows(evaluation['features'])
        for source,digest in sources.items(): require(sha(source)==digest,'Fonte alterada durante gravação; repita a avaliação.')
        write_new(folder/'manifesto.json',dict(id=draft_id,created_at=utc(),status='PRELIMINAR_NAO_LIBERADO',
                  parents=[p['name'] for p in parents],sources=sources,parameters=dict(gap_m=gap,level_mode=level_mode,cell_m=cell_m),
                  files={p.name:sha(p) for p in folder.iterdir()},note='Geometrias alteradas invalidam resultados e liberações anteriores. Não integra o catálogo GNSS operacional.'))
    except BaseException:
        shutil.rmtree(folder,ignore_errors=True);raise
    return draft_id,folder,evaluation


def rectangle_feature(crs, center_map, width_m, height_m, angle_deg=0):
    width,height=number(width_m),number(height_m)
    require(.1 <= width <= 10000 and .1 <= height <= 10000,'Dimensões inválidas.')
    x,y=center_map
    e,n=Transformer.from_crs(3857,crs,always_xy=True).transform(number(x),number(y),errcheck=True)
    geom=box(e-width/2,n-height/2,e+width/2,n+height/2)
    geom=affinity.rotate(geom,number(angle_deg),origin='centroid')
    tf=Transformer.from_crs(crs,4326,always_xy=True)
    return dict(type='Feature',geometry=mapping(geometry_transform(tf.transform,geom)),properties={})
