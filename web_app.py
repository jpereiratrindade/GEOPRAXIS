#!/usr/bin/env python3
"""GEOPRAXIS — interface local de planejamento do terreno. Execute no Toolbox com web.sh."""
import base64
import io
import numpy as np
import argparse
import csv
import json
import math
import zipfile
import shapefile
from pyproj.exceptions import ProjError
from shapely.errors import GEOSException
import os
from pathlib import Path
import subprocess
import sys
import threading
from datetime import datetime, timezone
from uuid import uuid4

import rasterio
from flask import Flask, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.utils import secure_filename

BASE = Path(__file__).resolve().parent
RESULTS = BASE / 'resultados'
DATA = BASE / 'dados'
app = Flask(__name__, static_folder=str(BASE / 'web'), static_url_path='/static')
app.config['MAX_CONTENT_LENGTH'] = 1024 * 1024 * 1024
lock = threading.Lock()
active = None


def fail(message, status=400):
    return jsonify(error=message), status


def metadata(path):
    path = Path(path).expanduser().resolve()
    if path.suffix.lower() not in ('.tif', '.tiff') or not path.is_file():
        raise ValueError('Selecione um arquivo GeoTIFF existente (.tif ou .tiff).')
    try:
        with rasterio.open(path) as src:
            if (not src.crs or not src.crs.is_projected or
                src.crs.linear_units.lower() not in ('metre', 'meter', 'm', 'metres', 'meters')):
                raise ValueError('O GeoTIFF precisa estar em um sistema projetado em metros.')
            if src.transform.b or src.transform.d:
                raise ValueError('Reprojete o raster para uma grade sem rotação antes de processar.')
            return dict(path=str(path), name=path.name, crs=str(src.crs),
                        width=src.width, height=src.height, resolution=list(src.res), bytes=path.stat().st_size)
    except rasterio.errors.RasterioError as exc:
        raise ValueError('Não foi possível ler o GeoTIFF de elevação.') from exc


def result_folder(name):
    if Path(name).name != name:
        raise ValueError('Execução inválida.')
    p = (RESULTS / name).resolve()
    if not p.is_relative_to(RESULTS.resolve()) or not p.is_dir():
        raise ValueError('Execução não encontrada.')
    return p


def read_json(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def manifest(folder, value):
    temp = folder / 'execucao.tmp'
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    temp.replace(folder / 'execucao.json')


def run_job(folder, job, params):
    global active
    try:
        with (folder / 'processamento.log').open('w', buffering=1) as log:
            commands = [
                [sys.executable, '-u', str(BASE / 'planejar_telado.py'), job['source']['path'],
                 '--out', str(folder / 'diagnostico'), '--cell', '0.5'],
                [sys.executable, '-u', str(BASE / 'quadros.py'), job['source']['path'],
                 '--out', str(folder / 'quadros'), '--cell', str(params['cell']),
                 '--gap', str(params['gap']), '--blade', str(params['blade']),
                 '--angle-step', str(params['angle_step']), '--sizes', *params['sizes']]]
            for stage, command in zip(('diagnostico', 'quadros'), commands):
                job['stage'] = stage
                manifest(folder, job)
                completed = subprocess.run(command, cwd=BASE, stdout=log, stderr=subprocess.STDOUT,
                                           env={**os.environ, 'MPLBACKEND': 'Agg'})
                if completed.returncode:
                    raise RuntimeError(f'Falha no processamento de {stage}. Consulte o registro da execução.')
        job.update(status='concluido', stage='concluido')
    except Exception as exc:
        job.update(status='erro', error=str(exc))
    finally:
        job['finished_at'] = datetime.now(timezone.utc).isoformat()
        manifest(folder, job)
        with lock:
            active = None


@app.before_request
def local_write():
    # Interface de usuário único; recusa escritas vindas de outras páginas.
    if request.method == 'POST':
        from urllib.parse import urlsplit
        origin = request.headers.get('Origin')
        if origin and urlsplit(origin).netloc != request.host:
            return fail('Origem não permitida.', 403)
        if request.headers.get('X-Geopraxis-Client') != 'web':
            return fail('Requisição inválida.', 403)


@app.errorhandler(HTTPException)
def http_error(exc):
    return fail('Arquivo muito grande. Limite de envio: 1 GiB.' if exc.code == 413 else exc.description, exc.code)


@app.get('/')
def index():
    return send_from_directory(BASE / 'web', 'index.html')


@app.get('/api/images')
def images():
    files = sorted([*DATA.glob('*.tif'), *DATA.glob('*.tiff')])
    files.sort(key=lambda p: p.name != 'telado_recorte.tif')
    return jsonify([dict(path=str(p.resolve()), name=p.name) for p in files])


@app.post('/api/inspect')
def inspect_image():
    try:
        body = request.get_json(silent=True) or {}
        if not isinstance(body, dict):
            return fail('Informe o caminho da imagem.')
        return jsonify(metadata(body.get('path', '')))
    except (ValueError, OSError) as exc:
        return fail(str(exc))


@app.post('/api/upload')
def upload():
    uploaded = request.files.get('image')
    if not uploaded or Path(uploaded.filename or '').suffix.lower() not in ('.tif', '.tiff'):
        return fail('Envie um GeoTIFF de elevação (.tif ou .tiff).')
    DATA.mkdir(exist_ok=True)
    path = DATA / f'{uuid4().hex[:12]}_{secure_filename(uploaded.filename)}'
    try:
        uploaded.save(path)
        return jsonify(metadata(path)), 201
    except (ValueError, OSError) as exc:
        path.unlink(missing_ok=True)
        return fail(str(exc))


@app.post('/api/jobs')
def start_job():
    global active
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return fail('Envie um objeto com imagem e parâmetros.')
    try:
        source = metadata(body.get('path', ''))
        params = {key: float(body.get(key, value)) for key, value in
                  dict(cell=.2, gap=2, blade=.8, angle_step=5).items()}
        if not all(math.isfinite(v) for v in params.values()):
            raise ValueError('Os parâmetros precisam ser números finitos.')
        if not (.1 <= params['cell'] <= 2 and 0 <= params['gap'] <= 20 and
                .1 <= params['blade'] <= 5 and 1 <= params['angle_step'] <= 90):
            raise ValueError('Parâmetros fora dos limites indicados no formulário.')
        params['sizes'] = body.get('sizes', ['18x18', '15x22'])
        if (not isinstance(params['sizes'], list) or not params['sizes'] or
                len(set(params['sizes'])) != len(params['sizes']) or
                any(s not in ('18x18', '15x22') for s in params['sizes'])):
            raise ValueError('Selecione ao menos um dos formatos disponíveis.')
        dims = [float(v) for size in params['sizes'] for v in size.split('x')]
        for v in [params['gap'], params['blade'], *dims]:
            if not math.isclose(round(v / params['cell']) * params['cell'], v, abs_tol=1e-6):
                raise ValueError('Corredor, lâmina e dimensões precisam ser múltiplos da resolução.')
        with rasterio.open(source['path']) as src:
            w = math.ceil((src.bounds.right-src.bounds.left)/params['cell'])
            h = math.ceil((src.bounds.top-src.bounds.bottom)/params['cell'])
            if w*h > 2_500_000:
                raise ValueError('Imagem muito extensa nesta resolução. Aumente a resolução em metros ou recorte a área.')
    except (ValueError, TypeError, OSError) as exc:
        return fail(str(exc))
    with lock:
        if active:
            return fail('Já existe um processamento em andamento. Acompanhe-o no histórico.', 409)
        name = f"web_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:8]}"
        folder = RESULTS / name
        folder.mkdir(parents=True)
        job = dict(id=name, status='executando', stage='iniciando', source=source, parameters=params,
                   started_at=datetime.now(timezone.utc).isoformat())
        manifest(folder, job)
        active = name
        threading.Thread(target=run_job, args=(folder, job, params), daemon=True).start()
    return jsonify(job), 202


@app.get('/api/jobs')
def jobs():
    records = []
    for folder in sorted(RESULTS.iterdir(), reverse=True):
        if not folder.is_dir() or folder.is_symlink():
            continue
        job = read_json(folder / 'execucao.json')
        if job:
            records.append(job)
        elif (folder / 'quadros/comparacao.csv').exists():
            records.append(dict(id=folder.name, status='concluido', stage='concluido'))
    return jsonify(records)


@app.get('/api/jobs/<name>')
def detail(name):
    try:
        folder = result_folder(name)
    except ValueError as exc:
        return fail(str(exc), 404)
    job = read_json(folder / 'execucao.json', dict(id=name, status='concluido'))
    comparison = folder / 'quadros/comparacao.csv'
    if comparison.exists():
        with comparison.open() as f:
            job['comparison'] = list(csv.DictReader(f))
    job['metadata'] = read_json(folder / 'quadros/parametros.json', {})
    job['diagnostic'] = read_json(folder / 'diagnostico/resumo.json', {})
    job['files'] = [str(p.relative_to(folder)) for p in sorted(folder.rglob('*'))
                    if p.is_file() and not p.is_symlink() and p.suffix in ('.csv', '.tif', '.geojson', '.png', '.json', '.log')]
    log = folder / 'processamento.log'
    if log.exists():
        with log.open('rb') as f:
            f.seek(max(0, log.stat().st_size-24000))
            job['log'] = f.read().decode('utf-8', errors='replace')
    return jsonify(job)


@app.get('/api/files/<name>/<path:filename>')
def files(name, filename):
    try:
        folder = result_folder(name)
        file = (folder / filename).resolve()
        if not file.is_relative_to(folder) or not file.is_file():
            return fail('Arquivo não encontrado.', 404)
    except ValueError as exc:
        return fail(str(exc), 404)
    return send_file(file, as_attachment=request.args.get('download') == '1')


def viewer_path(body):
    if body.get('job'):
        folder = result_folder(body['job'])
        path = (folder / body.get('file', '')).resolve()
        if not path.is_relative_to(folder):
            raise ValueError('Arquivo inválido.')
    else:
        path = Path(body.get('path', '')).expanduser().resolve()
    if not path.is_file() or path.suffix.lower() not in ('.tif', '.tiff', '.geojson', '.shp', '.zip', '.csv'):
        raise ValueError('Selecione um GeoTIFF, GeoJSON, shapefile, ZIP ou CSV espacial existente.')
    return path


@app.post('/api/viewer')
def viewer():
    from rasterio.warp import calculate_default_transform, reproject, Resampling
    from matplotlib import colormaps
    from matplotlib.colors import to_hex
    from matplotlib.image import imsave
    from geopraxis.gnss.common import sha
    try:
        body = request.get_json(silent=True) or {}
        path = viewer_path(body)
        if path.suffix.lower() in ('.geojson','.shp','.zip','.csv'):
            from geopraxis.spatial import load_vector
            return jsonify(load_vector(path,body.get('vector_crs'),body.get('csv_format')))
        with rasterio.open(path) as src:
            if not src.crs:
                raise ValueError('O raster precisa ter um CRS definido.')
            band = int(body.get('band', 1))
            if not 1 <= band <= src.count:
                raise ValueError('Banda inválida.')
            transform, width, height = calculate_default_transform(src.crs, 'EPSG:3857', src.width, src.height, *src.bounds)
            scale = max(width, height) / 1024
            width, height = max(1, round(width / scale)), max(1, round(height / scale))
            transform = transform * rasterio.Affine.scale(scale, scale)
            values = np.full((height, width), np.nan, dtype='float32')
            reproject(rasterio.band(src, band), values, src_transform=src.transform,
                      src_crs=src.crs, dst_transform=transform, dst_crs='EPSG:3857',
                      dst_nodata=np.nan, resampling=Resampling.nearest)
            valid = np.isfinite(values)
            if not valid.any():
                raise ValueError('A banda não contém pixels válidos.')
            # Limites da banda original, sem NoData/NaN e sem limites fixos de cota.
            data_min, data_max = math.inf, -math.inf
            for _, window in src.block_windows(band):
                block = src.read(band, window=window, masked=True).compressed()
                block = block[np.isfinite(block)]
                if block.size:
                    data_min = min(data_min, float(block.min()))
                    data_max = max(data_max, float(block.max()))
            scale_mode = body.get('scale', 'auto')
            if scale_mode not in ('auto', 'percentile', 'symmetric'):
                raise ValueError('Escala inválida.')
            low, high = data_min, data_max
            if scale_mode == 'percentile':
                low, high = np.percentile(values[valid], [2, 98]).tolist()
                if low == high:
                    low, high = data_min, data_max
            elif scale_mode == 'symmetric':
                high = max(abs(data_min), abs(data_max))
                low = -high
            palette = body.get('palette', 'terrain')
            if palette not in ('terrain', 'viridis', 'gray', 'RdBu'):
                raise ValueError('Paleta inválida.')
            if low == high:
                normalized = np.full(values.shape, .5)
            else:
                normalized = (values-low)/(high-low)
            cmap = colormaps[palette]
            rgba = cmap(np.nan_to_num(np.clip(normalized, 0, 1)))
            legend = dict(colors=[to_hex(cmap(float(v))) for v in (np.linspace(0, 1, 9) if low != high else [.5, .5])],
                          zero_centered=bool(low < 0 < high and low == -high),
                          constant=bool(low == high), palette=palette)
            rgba[:, :, 3] = valid
            image = io.BytesIO()
            imsave(image, rgba, format='png')
            bounds = rasterio.transform.array_bounds(height, width, transform)
            return jsonify(kind='raster', name=path.name, bands=src.count, crs=str(src.crs),
                           bounds=list(bounds), min=low, max=high, scale=scale_mode,
                           data_min=data_min, data_max=data_max, legend=legend, sources={str(path):sha(path)},
                           image='data:image/png;base64,' + base64.b64encode(image.getvalue()).decode())
    except (ValueError, TypeError, OSError, rasterio.errors.RasterioError, RuntimeError, shapefile.ShapefileException, zipfile.BadZipFile, ProjError, GEOSException) as exc:
        return fail(str(exc))


@app.post('/api/viewer/sample')
def viewer_sample():
    from rasterio.warp import transform
    try:
        body = request.get_json(silent=True) or {}
        path = viewer_path(body)
        with rasterio.open(path) as src:
            x, y = transform('EPSG:3857', src.crs, [float(body['x'])], [float(body['y'])])
            row, col = src.index(x[0], y[0])
            if not (0 <= row < src.height and 0 <= col < src.width):
                return jsonify(value=None)
            band = int(body.get('band', 1))
            value = next(src.sample([(x[0], y[0])], indexes=band, masked=True))[0]
            return jsonify(value=float(value) if not np.ma.is_masked(value) and np.isfinite(value) else None)
    except (ValueError, TypeError, KeyError, OSError, rasterio.errors.RasterioError) as exc:
        return fail(str(exc))


from geopraxis.spatial_web import register as register_spatial
register_spatial(app, BASE, viewer_path)

from geopraxis.gnss.web import register as register_gnss
register_gnss(app, BASE, result_folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8086)
    args = parser.parse_args()
    RESULTS.mkdir(exist_ok=True)
    # Uma execução interrompida pelo encerramento do servidor não permanece em andamento.
    for path in RESULTS.glob('*/execucao.json'):
        job = read_json(path)
        if job.get('status') == 'executando':
            job.update(status='erro', error='Servidor encerrado antes da conclusão. Inicie uma nova execução.')
            manifest(path.parent, job)
    print(f'GEOPRAXIS: http://127.0.0.1:{args.port}', flush=True)
    app.run(host='127.0.0.1', port=args.port, debug=False, use_reloader=False)


if __name__ == '__main__':
    main()
