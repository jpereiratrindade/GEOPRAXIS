"""python3 -m geopraxis.gnss --help"""
import argparse
import json
import sys
from pyproj.exceptions import ProjError
from pathlib import Path

from .adapter import load_plan
from .common import read_json, write_new
from .control import validate_controls
from .exporter import export, preview, verify_export
from .field import import_field, reconstruct
from .products import surface_config
from .release import transition, revoke


def main():
    parser=argparse.ArgumentParser(description='GEOPRAXIS — referências ProMark e retorno GNSS, sem recalcular cenários.')
    sub=parser.add_subparsers(dest='command',required=True)
    for name in ('preview','export','validate','review'):
        p=sub.add_parser(name)
        p.add_argument('--source',required=True,type=Path,help='Pasta quadros/ de uma execução, ou fontes/ com --package.')
        p.add_argument('--movement-source',type=Path,help='Pasta REGERAR_NO_PC com referências pontuais CM; nunca offset histórico.')
        p.add_argument('--package',action='store_true')
        p.add_argument('--case',required=True);p.add_argument('--version',required=True)
        p.add_argument('--format',required=True);p.add_argument('--scenario',default='independente')
        p.add_argument('--terrain',type=Path,help='Terreno pontual para decape; CRS deve coincidir.')
        p.add_argument('--surface',type=Path,help='Configuração JSON; padrão: final.')
        if name in ('preview','export'):
            p.add_argument('--all',dest='all_points',action='store_true',help='Trabalho ALL de todos os quadros, com ajustes pontuais CM e fallback individual.')
            p.add_argument('--movement',action='store_true',help='Description com CT/AT em cm, usando terreno pontual.')
            p.add_argument('--mode',choices=('XY','XYZ'),default='XYZ')
            p.add_argument('--grid',type=float);p.add_argument('--quadro');p.add_argument('--faixa',type=int)
            p.add_argument('--operational',action='store_true');p.add_argument('--release',type=Path)
        if name=='export':
            p.add_argument('--output',required=True,type=Path);p.add_argument('--aggregated',action='store_true')
        if name=='validate':p.add_argument('--controls',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
        if name=='review':
            p.add_argument('--grid',type=float)
            p.add_argument('--state',required=True,choices=('CONFERIDO','LIBERADO','REVOGADO'))
            p.add_argument('--registry',required=True,type=Path);p.add_argument('--responsible',required=True)
            p.add_argument('--controls',type=Path);p.add_argument('--evidence',type=Path);p.add_argument('--reason')
    p=sub.add_parser('revoke');p.add_argument('--registry',required=True,type=Path);p.add_argument('--responsible',required=True);p.add_argument('--reason',required=True)
    p=sub.add_parser('verify');p.add_argument('folder',type=Path)
    p=sub.add_parser('import-field')
    for key in ('source','export','output','evidence'):p.add_argument('--'+key,required=True,type=Path)
    for key in ('vertical-reference','base-reference','responsible'):p.add_argument('--'+key,required=True)
    p=sub.add_parser('reconstruct');p.add_argument('--observations',required=True,type=Path);p.add_argument('--output',required=True,type=Path);p.add_argument('--cell',type=float,default=.8)
    a=parser.parse_args()
    try:
        if a.command in ('preview','export','validate','review'):
            plan=load_plan(a.source,a.case,a.version,a.format,a.scenario,a.package,a.terrain,a.movement_source)
            surface=surface_config(read_json(a.surface) if a.surface else None)
            if a.command in ('preview','export'):
                options=dict(config=surface,grid=a.grid,quadro=a.quadro,faixa=a.faixa,mode=a.mode,
                             operational=a.operational,release=a.release,all_points=a.all_points,movement=a.movement)
                if a.command=='preview':print(json.dumps(preview(plan,**options),indent=2,ensure_ascii=False))
                else:print(export(plan,a.output,aggregated=a.aggregated,**options))
            elif a.command=='validate':
                result=validate_controls(a.controls,plan);write_new(a.output,result)
                print(json.dumps(result,indent=2,ensure_ascii=False))
                if not result['passed']:return 2
            else:
                event=transition(a.registry,a.state,plan,surface,a.responsible,
                    read_json(a.evidence) if a.evidence else None,a.controls,a.reason,grid=a.grid)
                print(json.dumps(event,indent=2,ensure_ascii=False))
        elif a.command=='revoke':print(json.dumps(revoke(a.registry,a.responsible,a.reason),indent=2,ensure_ascii=False))
        elif a.command=='verify':print(json.dumps(verify_export(a.folder),indent=2,ensure_ascii=False))
        elif a.command=='import-field':print(import_field(a.source,a.export,a.output,a.vertical_reference,a.base_reference,a.responsible,a.evidence))
        else:print(reconstruct(a.observations,a.output,a.cell))
        return 0
    except (ValueError,OSError,KeyError,TypeError,ProjError) as exc:
        print(f'GEOPRAXIS GNSS: {exc}',file=sys.stderr)
        return 2


if __name__=='__main__':
    raise SystemExit(main())
