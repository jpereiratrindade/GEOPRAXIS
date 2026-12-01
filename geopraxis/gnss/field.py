"""Retorno medido separado do projeto; diferenças e reconstrução sem extrapolação."""
import csv
from datetime import datetime
from pathlib import Path

import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.transform import from_origin
from scipy.interpolate import griddata

from .common import number, require, sha, utc, write_new, read_json
from .exporter import verify_export
from .promark import decode


def import_field(source, export_folder, output, vertical_reference, base_reference, responsible, evidence):
    manifest=verify_export(export_folder)
    require(manifest['status']=='LIBERADO' and manifest['mode']=='XYZ', 'Comparação operacional exige projeto XYZ liberado.')
    control=manifest['release']['controls']
    require(vertical_reference==control['vertical_reference'], 'Referência vertical do retorno diverge do projeto.')
    require(all(str(v).strip() for v in (base_reference,responsible,evidence)), 'Base, responsável e evidência obrigatórios.')
    evidence_hash=sha(evidence)
    model_path=next(r['file'] for r in manifest['files'] if r['file'].endswith('pontos_projetados.json'))
    model=read_json(Path(export_folder)/model_path)
    planned={p['id']:p for p in model['points']}
    tf=Transformer.from_crs(4674,manifest['transform']['source_crs'],always_xy=True,allow_ballpark=False)
    rows=decode(source); observations=[]
    criteria=control['criteria']
    for row in rows:
        pid=row['Id']; require(pid in planned, f'Ponto observado não corresponde ao projeto: {pid}.')
        require(not row['Description'].startswith(('PREL_NAO_EXEC','PROJ_')), 'Referência projetada não pode ser importada como observação.')
        for a,b in (('X','Longitude'),('Y','Latitude'),('Z','Altitude')):
            require(abs(number(row[a])-number(row[b])) < 1e-9, 'Coordenadas duplicadas divergentes no retorno.')
        lon,lat,h=number(row['X']),number(row['Y']),number(row['Z'])
        require(-180<=lon<=180 and -90<=lat<=90, 'Eixos/limites inválidos no retorno.')
        e,n=tf.transform(lon,lat,errcheck=True)
        p=planned[pid]; horizontal=float(np.hypot(e-p['e'],n-p['n']))
        status=row['Status'].strip().upper()
        hrms,vrms=number(row['HRMS']),number(row['VRMS'])
        antenna=number(row['Antenna height'])
        require(hrms>=0 and vrms>=0 and antenna>0, 'Retorno sem métricas/antena válidas.')
        parts=[int(row[k]) for k in ('Year','Month','Day','Hour','Minute','Second')]
        millis=int(row['Millisecond']);require(0 <= millis <= 999, 'Milissegundo inválido.')
        timestamp=datetime(*parts,microsecond=millis*1000).isoformat()
        # Preserva hora do receptor sem inventar fuso; protocolo deve esclarecer a referência temporal.
        qualified=(status=='FIXED' and horizontal<=number(criteria['horizontal_tolerance_m']) and
                   hrms<=number(criteria['horizontal_tolerance_m']) and vrms<=number(criteria['vertical_tolerance_m']))
        expected=p['z']+manifest['offset_m']
        observations.append(dict(id=pid,quadro=p['quadro'],e=e,n=n,h=h,planned_h=expected,
            horizontal_error_m=horizontal,executed_minus_planned_m=h-expected,
            qualified=qualified,status=status,hrms_m=hrms,vrms_m=vrms,antenna_height_m=antenna,
            timestamp_receiver=timestamp,time_reference='RECEIVER_UNCONFIRMED_SEE_EVIDENCE',raw=row,record_type='FIELD_OBSERVATION'))
    output=Path(output);require(not output.exists(), 'Retorno já existe; preserve versões anteriores.')
    output.mkdir(parents=True)
    (output/'receptor_original.csv').write_bytes(Path(source).read_bytes())
    report=dict(schema=1,record_type='FIELD_OBSERVATIONS',created_at=utc(),responsible=responsible,
        vertical_reference=vertical_reference,base_reference=base_reference,
        evidence=dict(path=str(Path(evidence).resolve()),sha256=evidence_hash),
        export_path=str(Path(export_folder).resolve()),export_manifest_sha256=sha(Path(export_folder)/'manifesto.json'),
        source_sha256=sha(source),crs=manifest['transform']['source_crs'],identity=manifest['identity'],
        observations=observations,
        warning='Executado - projetado positivo indica superfície acima do projeto; não é recomendação automática de corte. '
                'Qualidade GNSS não comprova adequação do terreno. Observações reprovadas são preservadas, excluídas da reconstrução.')
    write_new(output/'observacoes.json',report)
    with (output/'comparacao.csv').open('x',newline='') as f:
        cols=['id','quadro','horizontal_error_m','planned_h','h','executed_minus_planned_m','qualified','status']
        writer=csv.DictWriter(f,fieldnames=cols,extrasaction='ignore');writer.writeheader();writer.writerows(observations)
    vals=np.array([p['executed_minus_planned_m'] for p in observations if p['qualified']])
    write_new(output/'resumo.json',dict(total=len(rows),qualified=len(vals),
        bias_m=float(vals.mean()) if len(vals) else None,
        rmse_m=float(np.sqrt(np.mean(vals**2))) if len(vals) else None,
        max_abs_m=float(np.max(abs(vals))) if len(vals) else None,
        source_sha256=sha(source),observation_sha256=sha(output/'observacoes.json')))
    return output


def reconstruct(observation_folder, output, cell=.8):
    observation_folder=Path(observation_folder)
    report=read_json(observation_folder/'observacoes.json')
    require(sha(observation_folder/'receptor_original.csv')==report['source_sha256'], 'Retorno original alterado.')
    require(sha(report['evidence']['path'])==report['evidence']['sha256'], 'Evidência de retorno alterada.')
    require(sha(observation_folder/'observacoes.json')==read_json(observation_folder/'resumo.json')['observation_sha256'], 'Observações alteradas.')
    export_folder=Path(report['export_path']);manifest=verify_export(export_folder)
    require(sha(export_folder/'manifesto.json')==report['export_manifest_sha256'], 'Exportação de referência alterada.')
    qualified=[p for p in report['observations'] if p['qualified']]
    require(len(qualified)>=3, 'Reconstrução exige ao menos três pontos qualificados não colineares por quadro.')
    cell=number(cell);require(cell>0, 'Resolução inválida.')
    xy=np.array([[p['e'],p['n']] for p in qualified]);lo=xy.min(axis=0);hi=xy.max(axis=0)
    width=max(1,int(np.ceil((hi[0]-lo[0])/cell)));height=max(1,int(np.ceil((hi[1]-lo[1])/cell)))
    require(width*height<=2_500_000, 'Grade muito extensa; aumente resolução.')
    transform=from_origin(lo[0],hi[1],cell,cell)
    xx,yy=np.meshgrid(lo[0]+(np.arange(width)+.5)*cell,hi[1]-(np.arange(height)+.5)*cell)
    executed=np.full((height,width),np.nan);planned=executed.copy()
    for q in sorted({p['quadro'] for p in qualified}):
        ps=[p for p in qualified if p['quadro']==q];coords=np.array([[p['e'],p['n']] for p in ps])
        require(len(ps)>=3 and np.linalg.matrix_rank(coords-coords.mean(axis=0))==2, f'{q}: pontos insuficientes/colineares.')
        h=griddata(coords,[p['h'] for p in ps],(xx,yy),method='linear')
        z=griddata(coords,[p['planned_h'] for p in ps],(xx,yy),method='linear')
        valid=np.isfinite(h)&np.isfinite(z)
        executed[valid]=h[valid];planned[valid]=z[valid]
    output=Path(output);require(not output.exists(), 'Reconstrução existente; use nova versão.');output.mkdir(parents=True)
    for name,arr in (('executado_gnss.tif',executed),('projetado_interpolado_gnss.tif',planned),('executado_menos_projetado_m.tif',executed-planned)):
        with rasterio.open(output/name,'w',driver='GTiff',width=width,height=height,count=1,dtype='float32',
                           crs=report['crs'],transform=transform,nodata=-9999,compress='deflate') as dst:
            dst.write(np.where(np.isfinite(arr),arr,-9999).astype('float32'),1)
    write_new(output/'reconstrucao.json',dict(created_at=utc(),method='linear_per_plot_no_extrapolation',
        vertical_reference=report['vertical_reference'],observations_sha256=sha(observation_folder/'observacoes.json'),
        cell_m=cell,identity=report['identity'],
        files={p.name:sha(p) for p in output.glob('*.tif')},
        limitation='Cobertura limitada ao envoltório das observações de cada quadro. Não é levantamento contínuo. '
                   'Superfície planejada interpolada nos mesmos pontos. Produtos GeoTIFF para nova análise/reconstrução no Paralaxe; integração externa não automatizada.'))
    return output
