"""Rotas locais para shapes e versões exploratórias de geometrias."""
from functools import wraps
import io
from pathlib import Path
import shutil
from uuid import uuid4
import zipfile

from flask import Blueprint, jsonify, request, send_file
from pyproj.exceptions import ProjError
from shapely.errors import GEOSException
import shapefile

from .gnss.common import require, read_json
from .spatial import load_vector, metric_source, transform_feature, evaluate, save_draft, rectangle_feature


def register(app, base, viewer_path):
    bp=Blueprint('spatial', __name__)
    storage=base/'campo_local'

    def handled(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except (ValueError, TypeError, OSError, KeyError, ProjError, GEOSException, shapefile.ShapefileException, zipfile.BadZipFile) as exc:
                return jsonify(error=str(exc)), 400
        return wrapped

    @bp.post('/api/viewer/upload-vector')
    @handled
    def upload():
        uploaded=request.files.get('vector')
        require(uploaded and Path(uploaded.filename or '').suffix.lower() in ('.zip','.geojson','.csv'),
                'Envie CSV espacial, GeoJSON ou ZIP com .shp, .shx, .dbf e .prj.')
        folder=storage/'vetores'/uuid4().hex
        folder.mkdir(parents=True)
        path=folder/('camada'+Path(uploaded.filename).suffix.lower())
        try:
            uploaded.save(path)
            require(path.stat().st_size <= 128*1024*1024, 'Vetor excede 128 MiB.')
            result=load_vector(path,request.form.get('crs') or None,request.form.get('csv_format') or None)
            require(bool(result['data']['features']),'Vetor sem geometrias.')
            result['ref']=dict(path=str(path),vector_crs=request.form.get('crs') or None,csv_format=request.form.get('csv_format') or None)
            result['name']=uploaded.filename
            return jsonify(result),201
        except BaseException:
            shutil.rmtree(folder,ignore_errors=True);raise

    def payload():
        body=request.get_json(silent=True)
        require(isinstance(body,dict), 'Envie objeto JSON.')
        raster=viewer_path(body['raster'])
        require(raster.suffix.lower() in ('.tif','.tiff'), 'Selecione um DSM de referência.')
        require(int(body['raster'].get('band',1))==1, 'O editor usa a banda 1 de elevação; selecione-a no DSM.')
        from .gnss.common import sha
        expected=body['raster'].get('expected_sources')
        if expected is not None:
            require(expected.get(str(raster.resolve()))==sha(raster),'DSM alterado desde a visualização; remova e abra a camada novamente.')
        return body,raster

    @bp.post('/api/editor/rectangle')
    @handled
    def rectangle():
        body,path=payload()
        with metric_source(path) as src:
            result=rectangle_feature(src.crs,body['center_map'],body['width_m'],body['height_m'],body.get('angle_deg',0))
        return jsonify(result)

    @bp.post('/api/editor/transform')
    @handled
    def transform():
        body,path=payload()
        with metric_source(path) as src:
            result=transform_feature(body['feature'],src.crs,body.get('options') or {})
        return jsonify(result)

    @bp.post('/api/editor/evaluate')
    @handled
    def evaluate_route():
        body,path=payload()
        return jsonify(evaluate(path,body['features'],body.get('gap_m',0),body.get('level_mode','balanced'),body.get('cell_m',.2)))

    @bp.post('/api/editor/save')
    @handled
    def save():
        body,path=payload()
        refs=body.get('parents',[])
        require(isinstance(refs,list) and len(refs)<=30, 'Fontes de rascunho inválidas.')
        parents=[]
        for ref in refs:
            parent=load_vector(viewer_path(ref),ref.get('vector_crs'),ref.get('csv_format'))
            if ref.get('expected_sources') is not None:
                require(ref['expected_sources']==parent['sources'],'Vetor de origem alterado desde a abertura; reabra a camada.')
            parents.append(parent)
        draft_id,_,result=save_draft(base,path,body['features'],body.get('gap_m',0),body.get('level_mode','balanced'),parents,body.get('cell_m',.2))
        return jsonify(id=draft_id,evaluation=result,url=f'/api/editor/drafts/{draft_id}/download'),201

    @bp.get('/api/editor/drafts')
    @handled
    def drafts():
        result=[]
        for p in sorted((storage/'rascunhos').glob('*/manifesto.json'),reverse=True):
            m=read_json(p)
            result.append(dict(id=m['id'],name='Rascunho '+m['created_at'],path=str(p.parent/'geometrias.geojson'),status=m['status']))
        return jsonify(result)

    @bp.get('/api/editor/drafts/<draft_id>/download')
    @handled
    def download(draft_id):
        require(len(draft_id)==32 and all(c in '0123456789abcdef' for c in draft_id),'Rascunho inválido.')
        folder=storage/'rascunhos'/draft_id
        manifest=read_json(folder/'manifesto.json')
        from .gnss.common import sha
        for name,digest in manifest['files'].items():
            require(Path(name).name==name and sha(folder/name)==digest,'Integridade do rascunho violada.')
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
            for path in folder.iterdir():
                if path.is_file():z.write(path,path.name)
        buf.seek(0)
        return send_file(buf,mimetype='application/zip',as_attachment=True,download_name=f'GEOPRAXIS_RASCUNHO_{draft_id[:8]}.zip')

    app.register_blueprint(bp)
