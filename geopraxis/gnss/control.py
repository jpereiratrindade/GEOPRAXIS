"""Controle de datum por controles de ajuste e checagem independentes."""
from pathlib import Path
import numpy as np

from .common import fingerprint, number, read_json, require, sha

CRITERIA = ('vertical_tolerance_m', 'horizontal_tolerance_m', 'bias_tolerance_m',
            'trend_tolerance_m', 'uncertainty_limit_m', 'minimum_span_m')


def validate_controls(path, plan):
    config = read_json(path)
    for key in ('responsible','date','justification','vertical_reference','base_reference','antenna_protocol',
                'terrain_point_protocol','slope_assessment','georeferencing_review'):
        require(bool(str(config.get(key, '')).strip()), f'Controle sem {key}.')
    require(config.get('crs') == plan.crs, 'CRS dos controles diverge do planejamento.')
    require(config.get('target_vertical_type') == 'ELLIPSOIDAL', 'O receptor exige altura elipsoidal validada; altitude ortométrica não é compatível.')
    require(config.get('method') == 'CONSTANT_OFFSET', 'Somente correção constante validada nesta versão.')
    criteria = config['criteria']
    for k in CRITERIA:
        require(number(criteria[k]) > 0, f'Critério positivo obrigatório: {k}.')
    refs = config.get('evidence', [])
    require(bool(refs), 'Controles exigem evidência de levantamento e terreno.')
    for ref in refs:
        require(sha(ref['path']) == ref['sha256'], 'Evidência de controle alterada.')
    rows = config['controls']
    require(len({r['id'] for r in rows}) == len(rows), 'Controle duplicado.')
    role_rows = {}
    residuals, failures = [], []
    for role in ('adjustment', 'check'):
        selected = [r for r in rows if r.get('role') == role]
        require(len(selected) >= 3, 'Exigir ao menos três controles de ajuste e três independentes.')
        xy = np.array([[number(r['terrain_e']),number(r['terrain_n'])] for r in selected])
        centered = xy-xy.mean(axis=0)
        require(np.linalg.matrix_rank(centered) == 2, 'Controles colineares ou coincidentes.')
        require(min(np.ptp(xy,axis=0)) >= number(criteria['minimum_span_m']), 'Controles sem distribuição espacial mínima aprovada.')
        role_rows[role] = selected
    require(len(rows) == sum(map(len,role_rows.values())), 'Papel de controle inválido.')
    # Checagens devem envolver o terreno dos quadros, não somente um canto do levantamento.
    check_xy = np.array([[number(r['terrain_e']),number(r['terrain_n'])] for r in role_rows['check']])
    from scipy.spatial import Delaunay
    hull = Delaunay(check_xy)
    centers = np.array([[r['centro_x_m'],r['centro_y_m']] for r in plan.plots.values()])
    if not np.all(hull.find_simplex(centers) >= 0):
        failures.append('Controles independentes não envolvem todos os centros dos quadros.')
    delta = float(np.median([number(r['gnss_h'])-number(r['terrain_z']) for r in role_rows['adjustment']]))
    for r in rows:
        require(r.get('solution') == 'FIXED' and r.get('ground_point') is True and r.get('independent') == (r['role']=='check'),
                'Controle exige FIXED, ponto de solo e independência explícita.')
        require(number(r['antenna_height_m']) > 0, 'Altura de antena ausente/inválida.')
        ex = number(r['gnss_e'])-number(r['terrain_e'])
        ey = number(r['gnss_n'])-number(r['terrain_n'])
        horizontal = float(np.hypot(ex,ey))
        uncertainty = number(r['uncertainty_m'])
        require(uncertainty >= 0, 'Incerteza negativa.')
        slope_error = abs(number(r['slope_m_per_m']))*horizontal
        residual = number(r['gnss_h'])-number(r['terrain_z'])-delta
        if horizontal > number(criteria['horizontal_tolerance_m']): failures.append(f'{r["id"]}: erro horizontal.')
        if uncertainty > number(criteria['uncertainty_limit_m']): failures.append(f'{r["id"]}: incerteza excessiva.')
        if abs(residual)+uncertainty+slope_error > number(criteria['vertical_tolerance_m']):
            failures.append(f'{r["id"]}: residual + incerteza + efeito do declive excede tolerância.')
        residuals.append(dict(id=r['id'],role=r['role'],residual_m=residual,horizontal_m=horizontal,
                              dx_m=ex,dy_m=ey,slope_error_m=slope_error,uncertainty_m=uncertainty))
    checks = [r for r in residuals if r['role']=='check']
    vals = np.array([r['residual_m'] for r in checks])
    xy = check_xy-check_xy.mean(axis=0)
    coeff = np.linalg.lstsq(np.column_stack((xy,np.ones(len(xy)))),vals,rcond=None)[0]
    all_xy = np.array([xy for poly in plan.polygons.values() for xy in poly])-check_xy.mean(axis=0)
    trend = float(np.ptp(all_xy @ coeff[:2]))
    bias = float(vals.mean())
    hbias = float(np.hypot(np.mean([r['dx_m'] for r in checks]),np.mean([r['dy_m'] for r in checks])))
    if abs(bias) > number(criteria['bias_tolerance_m']): failures.append('Viés vertical independente excessivo.')
    if hbias > number(criteria['horizontal_tolerance_m']): failures.append('Viés horizontal sistemático.')
    if trend > number(criteria['trend_tolerance_m']): failures.append('Tendência espacial: correção constante inadequada.')
    return dict(schema=1, plan_sha256=plan.digest, config_path=str(Path(path).resolve()),
                config_sha256=sha(path), evidence=refs, criteria=criteria, offset_m=delta,
                vertical_reference=config['vertical_reference'], responsible=config['responsible'],
                residuals=residuals, bias_m=bias, rmse_m=float(np.sqrt(np.mean(vals**2))),
                max_abs_m=float(np.max(abs(vals))), horizontal_bias_m=hbias,
                trend_over_plots_m=trend, trend_coefficients=coeff.tolist(),
                passed=not failures, failures=failures)
