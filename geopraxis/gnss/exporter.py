import csv
import io
import json
from pathlib import Path
import shutil
import tempfile
import zipfile

from . import VERSION
from .adapter import select_points
from .common import fingerprint, require, sha, utc, write_new
from .products import apply_surface, surface_config, volumes
from .promark import Horizontal, encode
from .release import operational_gate, snapshot


def prepare(plan, config=None, grid=None, quadro=None, faixa=None, mode='XYZ', release=None, operational=False, all_points=False, movement=False):
    for key,path in plan.source_paths.items():
        require(sha(path) == plan.sources[key], 'Fonte alterada após leitura do planejamento.')
    require(not all_points or (quadro is None and faixa is None), 'ALL exige todos os quadros/faixas de um único arranjo/cenário.')
    require(not (mode == 'XY' and (all_points or movement)), 'ALL/ajustes em cm exigem XYZ, com Z como cota-alvo.')
    config = surface_config(config)
    vertices,cells = select_points(plan,grid,quadro,faixa)
    # Mapas de espessura por ID só são compatíveis com a grade em que foram aprovados.
    if any(isinstance(config.get(k),dict) for k in ('depth_m','recomposition_m')):
        require(grid is None or grid == plan.grid, 'Espessuras por ponto exigem malha de origem.')
    release_event = operational_gate(release,plan,config,grid) if operational else None
    require(not (operational and mode == 'XY'), 'XY com Z=0 é somente legado horizontal preliminar.')
    vertices,cells = apply_surface(plan,vertices,cells,config)
    if movement or all_points:
        from .movement import annotate
        vertices,cells = annotate(plan,vertices,cells,config)
    else:
        for p in vertices+cells:
            p.pop('adjustment_cm',None)
            p.pop('mixed',None)
    return dict(vertices=vertices,cells=cells,surface=config,release=release_event,
                status='LIBERADO' if operational else 'PRELIMINAR',
                offset=release_event['controls']['offset_m'] if release_event else 0.,mode=mode,
                selection=dict(grid_m=grid or plan.grid,quadro=quadro,faixa=faixa),
                all_points=all_points,movement=movement or all_points)


def preview(plan, **options):
    data = prepare(plan,**options)
    tf = Horizontal(plan.crs)
    examples=[]
    for p in (data['vertices']+data['cells'])[:5]:
        lon,lat=tf.xy(p['e'],p['n'])
        examples.append(dict(id=p['id'],lon=lon,lat=lat,z=0 if data['mode']=='XY' else p['z']+data['offset'],
                             adjustment_cm=p.get('adjustment_cm'),mixed=p.get('mixed',False)))
    return dict(identity=plan.identity,plan_sha256=plan.digest,snapshot=snapshot(plan,data['surface'],data['selection']['grid_m']),
                status=data['status'],vertices=len(data['vertices']),cells=len(data['cells']),
                selection=data['selection'],all_points=data['all_points'],movement=data['movement'],examples=examples,transform=tf.provenance(),
                warning='XY: Z=0, ignorar Cort/Aterro.' if data['mode']=='XY' else
                'Prévia de projeto; cotas DSM sem datum validado.' if not options.get('operational') else
                'Referência liberada; conferir RTK, antena e tolerâncias no ponto.')


def export(plan, output, aggregated=False, **options):
    output=Path(output).resolve()
    require(not output.exists(), 'Destino já existe; exportações nunca são sobrescritas.')
    data=prepare(plan,**options)
    tf=Horizontal(plan.crs)
    fmt=plan.identity['formato']; code={'18x18':'18','15x22':'15'}.get(fmt,fmt.replace('x','X'))
    vertices,cells=data['vertices'],data['cells']
    jobs={}
    for q in sorted({p['quadro'] for p in cells}):
        vs=[p for p in vertices if p['quadro']==q]
        cs=[p for p in cells if p['quadro']==q]
        jobs[f'B{code}{q}.csv']=vs+cs
        for f in sorted({p['faixa'] for p in cs}):
            jobs[f'B{code}{q}F{f:02d}.csv']=[p for p in cs if p['faixa']==f]
    if data['all_points']:
        jobs[f'GP{code}ALL.csv']=[p for q in sorted({p['quadro'] for p in cells})
                                 for p in [v for v in vertices if v['quadro']==q]+[c for c in cells if c['quadro']==q]]
    if aggregated or data['all_points']:
        jobs[f'GP{code}{data["mode"]}.csv']=vertices
        jobs[f'GP{code}MAL.csv']=cells
    suffix={'final':'','decape':'D','subleito':'S'}[data['surface']['type']]
    if suffix:
        jobs={name.removesuffix('.csv')+suffix+'.csv':points for name,points in jobs.items()}
    output.parent.mkdir(parents=True,exist_ok=True)
    temp=Path(tempfile.mkdtemp(prefix='.gnss-',dir=output.parent))
    try:
        folder=temp/('LIBERADO' if data['status']=='LIBERADO' else 'PRELIMINAR_NAO_EXECUTAR')/fmt/plan.identity['cenario']/data['surface']['type']
        folder.mkdir(parents=True)
        inventory=[]
        for name,points in sorted(jobs.items()):
            path=folder/name
            path.write_bytes(encode(points,tf,data['status'],data['mode'],data['offset']))
            inventory.append(dict(file=str(path.relative_to(temp)),points=len(points),sha256=sha(path)))
        # Modelo explícito separado do CSV nativo, que não comporta proveniência.
        model=folder/'pontos_projetados.json'
        write_new(model,dict(identity=plan.identity,record_type='PROJECTED_REFERENCE',
                            surface=data['surface']['type'],vertical_reference=data['release']['controls']['vertical_reference'] if data['release'] else 'DSM_NAO_VALIDADO',
                            offset_m=data['offset'],mode=data['mode'],z_field_reference='SOURCE_DSM',
                            points=[dict(p,z_project_source_m=p['z'],exported_z_m=0.0 if data['mode']=='XY' else p['z']+data['offset']) for p in vertices+cells]))
        inventory.append(dict(file=str(model.relative_to(temp)),points=len(vertices+cells),sha256=sha(model)))
        (temp/'FICHA_CAMPO.txt').write_text(
            f'GEOPRAXIS | {data["status"]} | {fmt} | {plan.identity["cenario"]} | {data["surface"]["type"]}\n'
            'Preferir um arquivo B... por quadro ou faixa; agregados não testados no equipamento.\n'
            'ALL contém todos os quadros de uma alternativa; capacidade completa não testada no aparelho.\n'
            'CT/AT em Description: estimativa inicial pontual em cm, não leitura atual. MISTA: corte e aterro na célula.\n'
            'Z é somente a cota-alvo em metros; nunca ajuste em cm. Não usar offset histórico como calibração.\n'
            'Projeto não é observação, rota de máquina nem quantidade de passes.\n'
            'PRELIMINAR: NÃO EXECUTAR. XY legado tem Z=0; ignorar Cort/Aterro.\n'
            'No produto LIBERADO: conferir referência, RTK FIXED, base e altura de antena.\n'
            'Usar diferença vertical somente na tolerância horizontal e vertical aprovada.\n'
            'Não inferir retirada/depósito de ponto isolado. GNSS não controla automaticamente a lâmina.\n'
            'Registrar medição independente antes/depois, ID, horário, FIXED, antena, HRMS/VRMS.\n'
            'Observar drenagem e encharcamento; guardar o trabalho medido original.\n',encoding='utf-8')
        inventory.append(dict(file='FICHA_CAMPO.txt',sha256=sha(temp/'FICHA_CAMPO.txt')))
        write_new(temp/'manifesto.json',dict(schema=1,software=VERSION,created_at=utc(),identity=plan.identity,
            status=data['status'],plan_sha256=plan.digest,snapshot=snapshot(plan,data['surface'],data['selection']['grid_m']),
            source_paths=plan.source_paths,sources=plan.sources,transform=tf.provenance(),
            parameters=data['selection'],all_points=data['all_points'],movement=data['movement'],
            capacity=dict(hardware_validated=False,maximum_points=None,fallback='Arquivos individuais por quadro/faixa'),surface=data['surface'],mode=data['mode'],offset_m=data['offset'],
            release=data['release'],release_history_path=str(Path(options['release']).resolve()) if data['release'] else None,
            counts=dict(plots=len({p['quadro'] for p in cells}),vertices=len(vertices),cells=len(cells),total=len(vertices)+len(cells)),
            volumes=volumes(plan,cells,data['surface']),files=inventory,
            precision='Formatação não indica acurácia. Datum vertical não convertido pelo WKT.',
            observations_fabricated=False))
        (temp/'manifesto.sha256').write_text(sha(temp/'manifesto.json')+'  manifesto.json\n',encoding='ascii')
        # Publicação local atômica, sem mesclar produtos de outra versão.
        for key,path in plan.source_paths.items():
            require(sha(path) == plan.sources[key], 'Fonte alterada durante exportação.')
        if options.get('operational'):
            operational_gate(options.get('release'),plan,data['surface'],data['selection']['grid_m'])
        temp.rename(output)
    except BaseException:
        shutil.rmtree(temp,ignore_errors=True)
        raise
    return output


def verify_export(folder):
    folder=Path(folder).resolve()
    require((folder/'manifesto.sha256').read_text().split()[0] == sha(folder/'manifesto.json'), 'Manifesto alterado.')
    manifest=json.loads((folder/'manifesto.json').read_text())
    expected={r['file'] for r in manifest['files']} | {'manifesto.json','manifesto.sha256'}
    actual={str(p.relative_to(folder)) for p in folder.rglob('*') if p.is_file()}
    require(expected == actual, 'Inventário de arquivos divergente.')
    for ref in manifest['files']:
        path=(folder/ref['file']).resolve()
        require(path.is_relative_to(folder) and sha(path)==ref['sha256'], 'Integridade da exportação violada.')
    for k,path in manifest['source_paths'].items():
        require(sha(path)==manifest['sources'][k], 'Fonte alterada desde a exportação.')
    if manifest['status']=='LIBERADO':
        from .release import history, evidence_check
        events=history(manifest['release_history_path'])
        require(events and events[-1]['status']=='LIBERADO' and events[-1]==manifest['release'],
                'Liberação revogada ou modificada após exportação.')
        evidence_check(events[-1]['evidence'])
        report=events[-1]['controls']
        require(sha(report['config_path'])==report['config_sha256'], 'Controle alterado.')
        for ref in report['evidence']:
            require(sha(ref['path'])==ref['sha256'], 'Evidência de controle alterada.')
    return manifest


def archive(folder):
    folder=Path(folder)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for path in sorted(folder.rglob('*')):
            if path.is_file():z.write(path,path.relative_to(folder))
    buf.seek(0)
    return buf
