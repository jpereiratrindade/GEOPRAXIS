"""Histórico local encadeado. Liberação explícita vinculada às entradas exatas."""
import fcntl
from pathlib import Path

from .common import fingerprint, read_json, require, sha, utc, write_new
from .control import validate_controls

CATEGORIES = ('scenario','soil','drainage','access','slopes','outlet','georeferencing','terrain')


def evidence_check(evidence):
    require(isinstance(evidence,dict) and all(k in evidence for k in CATEGORIES),
            'Evidências obrigatórias: '+', '.join(CATEGORIES))
    for key, ref in evidence.items():
        require(bool(ref.get('responsible')) and bool(ref.get('date')) and bool(ref.get('decision')),
                f'Evidência sem responsável, data ou decisão: {key}.')
        require(ref.get('approved') is True and sha(ref['path']) == ref['sha256'],
                f'Evidência não aprovada/alterada: {key}.')


def snapshot(plan, surface, grid=None):
    return fingerprint(dict(plan=plan.digest,surface=surface,grid_m=grid or plan.grid))


def history(folder):
    folder = Path(folder)
    events, previous = [], None
    for path in sorted(folder.glob('[0-9]*.json')):
        event = read_json(path)
        signature = event.pop('sha256')
        require(event['previous'] == previous and fingerprint(event) == signature, 'Histórico de liberação corrompido.')
        event['sha256'] = signature
        previous = signature
        events.append(event)
    return events


def transition(folder, target, plan, surface, responsible, evidence=None, controls=None, reason=None, grid=None):
    if target == 'REVOGADO':
        return revoke(folder,responsible,reason)
    from .adapter import select_points
    from .products import surface_config
    select_points(plan,grid)
    surface = surface_config(surface)
    require(target in ('CONFERIDO','LIBERADO','REVOGADO'), 'Transição inválida.')
    require(bool(responsible and responsible.strip()), 'Responsável obrigatório.')
    folder = Path(folder); folder.mkdir(parents=True,exist_ok=True)
    with (folder/'.lock').open('a') as mutex:
        fcntl.flock(mutex,fcntl.LOCK_EX)
        events = history(folder); prev = events[-1] if events else None
        state = prev['status'] if prev else 'PRELIMINAR'
        require(state != 'REVOGADO', 'Revisão revogada: crie nova versão de planejamento/revisão.')
        require((state,target) in (('PRELIMINAR','CONFERIDO'),('CONFERIDO','LIBERADO'),
                                  ('CONFERIDO','REVOGADO'),('LIBERADO','REVOGADO')), 'Transição de estado não permitida.')
        bound = snapshot(plan,surface,grid)
        if prev: require(prev['snapshot'] == bound, 'Entradas alteradas: revisão anterior invalidada; crie nova revisão.')
        if target != 'REVOGADO':
            report = validate_controls(controls,plan)
            require(report['passed'], 'Controles reprovados: '+'; '.join(report['failures']))
            evidence_check(evidence)
            if target == 'LIBERADO':
                require(responsible != prev['responsible'], 'Liberação exige responsável diferente da conferência.')
                require(fingerprint(report) == fingerprint(prev['controls']) and evidence == prev['evidence'],
                        'Controles/evidências mudaram após conferência; nova revisão necessária.')
        else:
            require(bool(reason and reason.strip()), 'Motivo de revogação obrigatório.')
            report, evidence = prev['controls'],prev['evidence']
        event = dict(status=target,snapshot=bound,identity=plan.identity,surface=surface,grid_m=grid or plan.grid,
                     responsible=responsible,date=utc(),reason=reason,controls=report,evidence=evidence,
                     previous=prev['sha256'] if prev else None)
        event['sha256'] = fingerprint(event)
        write_new(folder/f'{len(events)+1:06d}.json',event)
        return event


def operational_gate(folder, plan, surface, grid=None):
    require(folder, 'Exportação operacional exige histórico de liberação.')
    events = history(folder)
    require(events and events[-1]['status'] == 'LIBERADO', 'Exportação sem liberação ou revogada.')
    require(len(events) == 2 and events[0]['status'] == 'CONFERIDO' and
            events[0]['responsible'] != events[1]['responsible'], 'Sequência de conferência/liberação inválida.')
    event = events[-1]
    require(event['snapshot'] == snapshot(plan,surface,grid), 'Planejamento, datum ou superfície alterados: liberação inválida.')
    evidence_check(event['evidence'])
    report = validate_controls(event['controls']['config_path'],plan)
    require(report['passed'] and fingerprint(report) == fingerprint(event['controls']), 'Controle alterado/reprovado.')
    require(event['evidence'] == events[0]['evidence'] and event['controls'] == events[0]['controls'], 'Revisão divergente.')
    return event


def revoke(folder, responsible, reason):
    require(bool(responsible and responsible.strip()) and bool(reason and reason.strip()),
            'Responsável e motivo da revogação obrigatórios.')
    folder = Path(folder)
    require(folder.is_dir(), 'Histórico de liberação inexistente.')
    with (folder/'.lock').open('a') as mutex:
        fcntl.flock(mutex,fcntl.LOCK_EX)
        events=history(folder)
        require(events and events[-1]['status'] in ('CONFERIDO','LIBERADO'), 'Estado não permite revogação.')
        previous=events[-1]
        event={k:v for k,v in previous.items() if k != 'sha256'}
        event.update(status='REVOGADO',responsible=responsible,reason=reason,date=utc(),previous=previous['sha256'])
        event['sha256']=fingerprint(event)
        write_new(folder/f'{len(events)+1:06d}.json',event)
        return event
