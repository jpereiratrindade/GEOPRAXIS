"""Produtos de intervenção separados e balanços geométricos de referência."""
from .adapter import terrain_samples
from .common import number, require, sha


def surface_config(config=None):
    config = config or {'type':'final'}
    kind = config.get('type')
    require(kind in ('final','decape','subleito'), 'Superfície deve ser final, decape ou subleito.')
    if kind == 'final':
        require(set(config) == {'type'}, 'Superfície final não aceita espessura/offset manual.')
        return dict(config)
    for key in ('soil_management','storage','compaction','bulking','approval','responsible','date'):
        require(bool(config.get(key)), f'Produto {kind} exige {key}.')
    require(config.get('approved') is True, 'Espessuras/manejo não aprovados.')
    require(config.get('evidence'), 'Produto de solo exige evidência técnica.')
    for ref in config['evidence']:
        require(sha(ref['path']) == ref['sha256'], 'Evidência de solo alterada.')
    for key in ('depth_m','recomposition_m'):
        require(key in config, f'Informe {key}; não deduzir do DSM.')
        vals = config[key].values() if isinstance(config[key],dict) else [config[key]]
        require(all(number(v) > 0 for v in vals), 'Espessuras devem ser positivas e finitas.')
    for key in ('topsoil_density_kg_m3','subsoil_density_kg_m3','recomposition_density_kg_m3','transport_factor'):
        if key in config: require(number(config[key]) > 0, f'{key} inválido.')
    if 'loss_fraction' in config:
        require(0 <= number(config['loss_fraction']) < 1, 'Perda deve estar entre zero e um.')
    return dict(config)


def thickness(config, key, point):
    value = config[key]
    if isinstance(value,dict):
        require(point['id'] in value, f'Espessura ausente para {point["id"]}.')
        return number(value[point['id']])
    return number(value)


def apply_surface(plan, vertices, cells, config):
    config = surface_config(config)
    points = [dict(p,surface=config['type']) for p in vertices+cells]
    if config['type'] == 'decape':
        terrain = terrain_samples(plan,points)
        for p,z in zip(points,terrain): p['z'] = z-thickness(config,'depth_m',p)
    elif config['type'] == 'subleito':
        for p in points: p['z'] -= thickness(config,'recomposition_m',p)
    return points[:len(vertices)],points[len(vertices):]


def volumes(plan, cells, config):
    # As médias originais servem apenas à integração geométrica, nunca ao controle pontual.
    top, subcut, subfill = 0., 0., 0.
    if config['type'] != 'final':
        for p in cells:
            d = thickness(config,'depth_m',p)
            t = thickness(config,'recomposition_m',p)
            top += d*p['area_m2']
            difference = (plan.plots[p['quadro']]['cota_projetada_m']-t)-(p['terrain_mean']-d)
            subcut += max(-difference,0)*p['area_m2']
            subfill += max(difference,0)*p['area_m2']
    recomposition_volume = sum(thickness(config,'recomposition_m',p)*p['area_m2'] for p in cells) if config['type'] != 'final' else None
    density = config.get('topsoil_density_kg_m3')
    loss = config.get('loss_fraction')
    recovered_mass = top*number(density)*(1-number(config['loss_fraction'])) if density and 'loss_fraction' in config else None
    replacement_density = config.get('recomposition_density_kg_m3')
    required_mass = recomposition_volume*number(replacement_density) if replacement_density and recomposition_volume is not None else None
    return dict(recomposition_geometric_m3=recomposition_volume,
                recomposition_required_mass_kg=required_mass,
                topsoil_mass_balance_kg=recovered_mass-required_mass if recovered_mass is not None and required_mass is not None else None,
                subsoil_net_geometric_m3=subcut-subfill if config['type'] != 'final' else None,
                subsoil_net_mass_kg=(subcut-subfill)*number(config['subsoil_density_kg_m3']) if config.get('subsoil_density_kg_m3') else None,
                topsoil_geometric_m3=top if config['type'] != 'final' else None,
                subsoil_cut_lower_bound_m3=subcut if config['type'] != 'final' else None,
                subsoil_fill_lower_bound_m3=subfill if config['type'] != 'final' else None,
                topsoil_initial_mass_kg=top*number(density) if density else None,
                topsoil_recoverable_mass_kg=top*number(density)*(1-number(loss)) if density and loss is not None else None,
                topsoil_transported_m3=top*number(config['transport_factor']) if 'transport_factor' in config else None,
                note='Subsolo: limite inferior por médias de células; corte/aterro internos podem coexistir. '
                     'Sem integração do raster por espessura, não usar como orçamento executivo. '
                     'Volumes de origem preservados em fontes; densidades/perdas ausentes não são presumidas.')
