"""Rotas locais; usam a mesma validação da CLI e o gate de liberação."""
from functools import wraps
from pathlib import Path
from uuid import uuid4

from pyproj.exceptions import ProjError
from flask import Blueprint, jsonify, request, send_file

from .adapter import load_plan
from .common import ident, read_csv, read_json, require
from .exporter import archive, export, preview, verify_export


def register(app, base, result_folder):
    bp=Blueprint('gnss',__name__)
    exports=base/'campo_local'/'exportacoes'

    def handled(fn):
        @wraps(fn)
        def wrapper(*args,**kwargs):
            try:return fn(*args,**kwargs)
            except (ValueError,OSError,KeyError,TypeError,ProjError) as exc:return jsonify(error=str(exc)),400
        return wrapper

    @bp.get('/api/gnss/catalog/<job>')
    @handled
    def catalog(job):
        folder=result_folder(job)/'quadros'
        result=[]
        for row in read_csv(folder/'comparacao.csv'):
            fmt,scenario=ident(row['formato']),ident(row['cenario'])
            plots=read_csv(folder/fmt/scenario/'quadros.csv')
            result.append(dict(formato=fmt,cenario=scenario,quadros=[r['quadro'] for r in plots]))
        return jsonify(result)

    def inputs():
        body=request.get_json(silent=True)
        require(isinstance(body,dict), 'Envie objeto JSON.')
        folder=result_folder(body['job'])/'quadros'
        plan=load_plan(folder,body['case'],body['version'],body['formato'],body['cenario'],
                       terrain=body.get('terrain') or None,movement_source=body.get('movement_source') or None)
        config=read_json(body['surface_path']) if body.get('surface_path') else {'type':'final'}
        require(config['type']==body.get('surface','final'), 'Tipo de superfície diverge do artefato.')
        options=dict(config=config,grid=float(body.get('grid',plan.grid)),quadro=body.get('quadro') or None,
            faixa=int(body['faixa']) if body.get('faixa') else None,mode=body.get('mode','XYZ'),
            operational=body.get('operational') is True,release=body.get('release') or None,
            all_points=body.get('all_points') is True,movement=body.get('movement') is True)
        return body,plan,options

    @bp.post('/api/gnss/preview')
    @handled
    def preview_route():
        _,plan,options=inputs()
        return jsonify(preview(plan,**options))

    @bp.post('/api/gnss/export')
    @handled
    def export_route():
        body,plan,options=inputs()
        export_id=uuid4().hex
        folder=export(plan,exports/export_id,aggregated=body.get('aggregated') is True,**options)
        manifest=verify_export(folder)
        return jsonify(id=export_id,url=f'/api/gnss/download/{export_id}',
                       status=manifest['status'],counts=manifest['counts'],all_points=manifest['all_points']),201

    @bp.get('/api/gnss/download/<export_id>')
    @handled
    def download(export_id):
        require(len(export_id)==32 and all(c in '0123456789abcdef' for c in export_id), 'Exportação inválida.')
        folder=exports/export_id
        manifest=verify_export(folder)
        label='LIBERADO' if manifest['status']=='LIBERADO' else 'PRELIMINAR_NAO_EXECUTAR'
        return send_file(archive(folder),mimetype='application/zip',as_attachment=True,
                         download_name=f'GEOPRAXIS_{label}_{manifest["identity"]["formato"]}_{export_id[:8]}.zip')

    app.register_blueprint(bp)
