"""Dados sintéticos independentes do telado e de caminhos privados."""
import csv
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin
from pyproj import Transformer

from geopraxis.gnss.adapter import load_plan
from geopraxis.gnss.common import sha, write_new


def csv_file(path,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


def fixture(root):
    root=Path(root); folder=root/'quadros'/'18x18'/'independente';folder.mkdir(parents=True)
    e,n=783940.,6527860.;level=100.
    cells=[]
    for f in range(23):
        w=min(.8,18-f*.8)
        for c in range(23):
            h=min(.8,18-c*.8)
            current=100.+(f-11)*.01
            cells.append(dict(quadro='Q01',faixa=f+1,celula=c+1,x_utm_m=e+f*.8+w/2,
                y_utm_m=n+c*.8+h/2,area_m2=w*h,cota_atual_media_m=current,
                cota_projetada_m=level,corte_m3=max(current-level,0)*w*h,aterro_m3=max(level-current,0)*w*h))
    plot=dict(quadro='Q01',area_m2=324.,centro_x_m=e+9,centro_y_m=n+9,cota_projetada_m=level,
              corte_m3=sum(p['corte_m3'] for p in cells),aterro_m3=sum(p['aterro_m3'] for p in cells))
    csv_file(folder/'quadros.csv',[plot]);csv_file(folder/'celulas_madal.csv',cells)
    csv_file(folder/'faixas_madal.csv',[dict(quadro='Q01',faixa=1)])
    write_new(root/'quadros'/'parametros.json',dict(crs='EPSG:32721',blade_m=.8))
    tf=Transformer.from_crs(32721,4326,always_xy=True)
    poly=[(e,n+18),(e+18,n+18),(e+18,n),(e,n),(e,n+18)]
    write_new(folder/'quadros.geojson',dict(type='FeatureCollection',features=[dict(type='Feature',
        properties=plot,geometry=dict(type='Polygon',coordinates=[[list(tf.transform(*p)) for p in poly]]))]))
    terrain=root/'terrain.tif'
    with rasterio.open(terrain,'w',driver='GTiff',width=40,height=40,count=1,dtype='float32',crs='EPSG:32721',transform=from_origin(e-10,n+30,1,1),nodata=-9999) as dst:
        dst.write(np.full((40,40),100,dtype='float32'),1)
    plan=load_plan(root/'quadros','TEST','v1','18x18',terrain=terrain)
    evidence=root/'evidence.txt';evidence.write_text('SYNTHETIC TEST ONLY; NOT FIELD APPROVAL')
    evidence_ref=dict(path=str(evidence),sha256=sha(evidence))
    controls=[]
    for role,coords in [('adjustment',[(e-10,n-10),(e+60,n-10),(e-10,n+60)]),
                        ('check',[(e-20,n-20),(e+80,n-20),(e-20,n+80)])]:
        for i,(x,y) in enumerate(coords):
            controls.append(dict(id=f'{role}{i}',role=role,terrain_e=x,terrain_n=y,terrain_z=100,
                gnss_e=x,gnss_n=y,gnss_h=102.5,solution='FIXED',ground_point=True,independent=role=='check',
                antenna_height_m=2,uncertainty_m=.001,slope_m_per_m=0))
    config=dict(responsible='survey',date='2026-12-01',justification='synthetic tolerance for tests only',
        vertical_reference='TEST_ELLIPSOID',target_vertical_type='ELLIPSOIDAL',base_reference='test base',antenna_protocol='2m measured',
        terrain_point_protocol='synthetic point values',slope_assessment='flat',georeferencing_review='synthetic',
        crs=plan.crs,method='CONSTANT_OFFSET',evidence=[evidence_ref],controls=controls,
        criteria=dict(vertical_tolerance_m=.05,horizontal_tolerance_m=.02,bias_tolerance_m=.02,
                      trend_tolerance_m=.02,uncertainty_limit_m=.01,minimum_span_m=5))
    control_path=root/'controls.json';write_new(control_path,config)
    from geopraxis.gnss.release import CATEGORIES
    evidence_map={k:dict(**evidence_ref,approved=True,responsible='engineer',date='2026-12-01',decision='SYNTHETIC ONLY') for k in CATEGORIES}
    return plan,control_path,evidence_map
