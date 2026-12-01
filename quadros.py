#!/usr/bin/env python3
import argparse, csv, json, math
from pathlib import Path
import numpy as np
import rasterio as rio
from rasterio.warp import reproject, transform_geom
from rasterio.enums import Resampling
from affine import Affine
from scipy.ndimage import binary_erosion
from scipy.spatial import ConvexHull
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

def csvout(p,rows,fields=None):
    with p.open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=fields or list(rows[0]));w.writeheader();w.writerows(rows)
def integ(a):return np.pad(a,((1,0),(1,0))).cumsum(0).cumsum(1)
def win(s,h,w):return s[h:,w:]-s[:-h,w:]-s[h:,:-w]+s[:-h,:-w]
def main():
    p=argparse.ArgumentParser(description='Quadros nivelados no recorte completo; referência geométrica, não projeto executivo')
    p.add_argument('dsm');p.add_argument('--out',default='resultados/quadros');p.add_argument('--cell',type=float,default=.2);p.add_argument('--blade',type=float,default=.8);p.add_argument('--gap',type=float,default=2);p.add_argument('--sizes',nargs='+',default=['18x18','15x22']);p.add_argument('--angle-step',type=float,default=5);p.add_argument('--cotas',type=Path);a=p.parse_args();c=a.cell;out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    if not all(math.isfinite(v) for v in (c,a.blade,a.angle_step,a.gap)) or min(c,a.blade,a.angle_step)<=0 or a.gap<0 or a.angle_step>180: p.error('parâmetros devem ser finitos, positivos (gap pode ser zero); angle-step deve ser <= 180')
    def pix(v):
        n=round(v/c)
        if not math.isclose(n*c,v,abs_tol=1e-6):p.error(f'{v} deve ser múltiplo de {c}')
        return n
    bp=pix(a.blade);gap=pix(a.gap)
    formats={}
    for size in a.sizes:
        try:
            dims=tuple(float(v) for v in size.lower().split('x'))
            if len(dims)!=2 or not all(math.isfinite(v) and v>0 for v in dims):
                raise ValueError
        except ValueError:
            p.error(f'Formato inválido: {size}; use largura x comprimento, por exemplo 15x22')
        formats[size]=tuple(pix(v) for v in dims)
    if min([bp]+[v for f in formats.values() for v in f])<1:p.error('dimensões inválidas')
    with rio.open(a.dsm) as src:
        crs=src.crs;st=src.transform;left,bottom,right,top=src.bounds
        if not crs or not crs.is_projected or crs.linear_units.lower() not in ('metre','meter','m','metres','meters') or st.b or st.d:p.error('DSM projetado em metros sem rotação necessário')
        raw=src.read(1,masked=True).astype('float32').filled(np.nan)
    valid=np.isfinite(raw)
    if not valid.any(): p.error('DSM sem células válidas')
    area0=float(valid.sum()*abs(st.a*st.e));stats=np.percentile(raw[valid],[0,2,50,98,100]).tolist();bt=Affine(c,0,left,0,-c,top);shape=(math.ceil((top-bottom)/c),math.ceil((right-left)/c))
    if math.prod(shape)>5_000_000:p.error('recorte grande demais: aumente --cell')
    def warp(v,st,dt,sh,nodata):
        b=np.full(sh,nodata if nodata is not None else 0,dtype='float32');reproject(v,b,src_transform=st,dst_transform=dt,src_crs=crs,dst_crs=crs,src_nodata=nodata,dst_nodata=nodata,resampling=Resampling.average);return b
    base=warp(raw,st,bt,shape,np.nan);cover=warp(valid.astype('float32'),st,bt,shape,None);del raw,valid
    strict=binary_erosion((cover>=.9999)&np.isfinite(base),structure=np.ones((3,3)),border_value=0);r,k=np.where(strict);xy=np.column_stack((left+(k+.5)*c,top-(r+.5)*c));
    if len(xy)<3 or np.linalg.matrix_rank(xy-xy.mean(0))<2: p.error('Área válida insuficiente para buscar quadros nesta resolução')
    center=xy.mean(0);hull=xy[ConvexHull(xy).vertices];edges=np.roll(hull,-1,axis=0)-hull;candidates=np.unique(np.round(np.degrees(np.arctan2(edges[:,1],edges[:,0]))%90,5))
    def span(ang):
        q=np.radians(ang);u=np.array([np.cos(q),np.sin(q)]);v=np.array([-np.sin(q),np.cos(q)]);return np.ptp((hull-center)@u)*np.ptp((hull-center)@v)
    orient=float(min(candidates,key=span));coef=np.linalg.lstsq(np.column_stack((xy-center,np.ones(len(xy)))),base[r,k],rcond=None)[0];corners=np.array([[left,top],[right,top],[right,bottom],[left,bottom]])-center
    def grid(ang):
        q=np.radians(ang);u=np.array([np.cos(q),np.sin(q)]);v=np.array([-np.sin(q),np.cos(q)]);us=corners@u;vs=corners@v;umin=np.floor(us.min()/c)*c;vmax=np.ceil(vs.max()/c)*c;origin=center+umin*u+vmax*v;sh=(math.ceil((vmax-vs.min())/c),math.ceil((us.max()-umin)/c));t=Affine(c*u[0],-c*v[0],origin[0],c*u[1],-c*v[1],origin[1]);z=warp(base,bt,t,sh,np.nan);good=(warp(strict.astype('float32'),bt,t,sh,None)>=.9999)&np.isfinite(z);return t,z,good
    best={};trials=[]
    for ang in sorted(set(np.round(np.r_[np.arange(0,180,a.angle_step),orient,(orient+90)%180],5))):
        t,z,good=grid(ang);i=integ(good.astype('int32'));v=np.where(good,z-stats[2],0).astype('float64');s=integ(v);ss=integ(v*v)
        for size,(pw,ph) in formats.items():
            if ph>z.shape[0] or pw>z.shape[1]:continue
            n=pw*ph;r,k=np.where(win(i,ph,pw)==n)
            if not len(r):continue
            sm=win(s,ph,pw)[r,k];var=np.maximum(0,win(ss,ph,pw)[r,k]-sm*sm/n);sh,sw=ph+gap,pw+gap;idx=(r%sh)*sw+k%sw;counts=np.bincount(idx,minlength=sh*sw);cost=np.bincount(idx,weights=var,minlength=sh*sw);maxn=counts.max();ix=np.where(counts==maxn)[0];pick=ix[np.argmin(cost[ix])];score=(int(maxn),-float(cost[pick]));trials.append({'formato':size,'angulo':float(ang),'quadros':int(maxn),'soma_quadrados':float(cost[pick])})
            if size not in best or score>best[size][0]:best[size]=(score,float(ang),sorted(zip(r[idx==pick].tolist(),k[idx==pick].tolist())))
    if not best:p.error('nenhum quadro cabe')
    csvout(out/'busca_layout.csv',trials);summary=[];overrides={};used=set()
    if a.cotas:
        with a.cotas.open() as f:
            for row in csv.DictReader(f):
                key=(row['formato'],row['quadro']);value=float(row['cota_m'])
                if key in overrides or not math.isfinite(value):p.error('cota inválida/duplicada')
                overrides[key]=value
    for size,(_,ang,locs) in best.items():
        t,z,good=grid(ang);h,w=z.shape;pw,ph=formats[size];folder=out/size;folder.mkdir(exist_ok=True);plots=[];occupied=np.zeros(z.shape,bool)
        for n,(r,k) in enumerate(locs,1):
            sl=np.s_[r:r+ph,k:k+pw];assert good[sl].all() and not occupied[sl].any();occupied[sl]=True;plots.append((f'Q{n:02d}',r,k,sl,z[sl].astype('float64')))
        def raster(path,arr):
            with rio.open(path,'w',driver='GTiff',height=h,width=w,count=1,dtype='float32',crs=crs,transform=t,nodata=-9999,compress='deflate') as f:f.write(np.where(np.isfinite(arr),arr,-9999).astype('float32'),1)
        raster(folder/'dsm_trabalho.tif',z);raster(folder/'area_sem_quadro.tif',np.where(np.isfinite(z),~occupied,np.nan));means=np.array([v.mean() for *_,v in plots]);common=means.mean();vals=[np.sort(v.ravel()) for *_,v in plots];lo,hi=0.,1.
        for _ in range(36):
            mid=(lo+hi)/2;levels=np.array([np.quantile(v,mid) for v in vals])
            if levels.mean()<common:lo=mid
            else:hi=mid
        levels=np.array([np.quantile(v,(lo+hi)/2) for v in vals]);levels+=common-levels.mean();modes={'independente':means,'compensado':levels,'cota_comum':np.full(len(plots),common)};custom=[overrides.get((size,q[0])) for q in plots]
        if any(v is not None for v in custom):
            if any(v is None for v in custom):p.error('cotas personalizadas incompletas')
            modes['personalizado']=custom;used.update((size,q[0]) for q in plots)
        csvout(folder/'cotas_referencia.csv',[{'formato':size,'quadro':q[0],'cota_m':v} for q,v in zip(plots,means)])
        for mode,levels in modes.items():
            d=folder/mode;d.mkdir(exist_ok=True);target=np.full(z.shape,np.nan);rows=[];cells=[];strips=[];features=[];centers={}
            def vol(delta):return float(np.maximum(-delta,0).sum()*c*c),float(np.maximum(delta,0).sum()*c*c)
            for (qid,r,k,sl,v),level in zip(plots,levels):
                target[sl]=level;dd=level-v;cut,fill=vol(dd);net=cut-fill;x,y=t*(k+pw/2,r+ph/2);centers[qid]=(x,y);row={'quadro':qid,'area_m2':pw*ph*c*c,'cota_media_m':float(v.mean()),'cota_projetada_m':float(level),'corte_m3':cut,'aterro_m3':fill,'saldo_m3':net,'classe':'DOADOR' if net>.01 else 'RECEPTOR' if net<-.01 else 'EQUILIBRADO','corte_max_m':float(np.maximum(-dd,0).max()),'aterro_max_m':float(np.maximum(dd,0).max()),'centro_x_m':x,'centro_y_m':y};rows.append(row);poly={'type':'Polygon','coordinates':[[t*q for q in [(k,r),(k+pw,r),(k+pw,r+ph),(k,r+ph),(k,r)]]]};features.append({'type':'Feature','geometry':transform_geom(crs,'EPSG:4326',poly),'properties':row})
                for j,k0 in enumerate(range(0,pw,bp),1):
                    k1=min(k0+bp,pw);cu,fi=vol(dd[:,k0:k1]);xx,yy=t*(k+(k0+k1)/2,r+ph/2);strips.append({'quadro':qid,'faixa':j,'largura_m':(k1-k0)*c,'comprimento_m':ph*c,'x_centro_m':xx,'y_centro_m':yy,'corte_m3':cu,'aterro_m3':fi})
                    for n,r0 in enumerate(range(0,ph,bp),1):
                        r1=min(r0+bp,ph);sub=dd[r0:r1,k0:k1];cu,fi=vol(sub);xx,yy=t*(k+(k0+k1)/2,r+(r0+r1)/2);cells.append({'quadro':qid,'faixa':j,'celula':n,'x_utm_m':xx,'y_utm_m':yy,'area_m2':sub.size*c*c,'cota_atual_media_m':float(level-sub.mean()),'cota_projetada_m':float(level),'ajuste_medio_cm':float(sub.mean()*100),'corte_m3':cu,'aterro_m3':fi})
            delta=target-z;combined=np.where(occupied,target,z);raster(d/'cota_projetada.tif',target);raster(d/'corte_aterro_m.tif',np.where(np.isfinite(z),np.where(occupied,delta,0),np.nan));raster(d/'superficie_combinada.tif',combined);csvout(d/'quadros.csv',rows);csvout(d/'faixas_madal.csv',strips);csvout(d/'celulas_madal.csv',cells);(d/'quadros.geojson').write_text(json.dumps({'type':'FeatureCollection','features':features},ensure_ascii=False))
            supply={q['quadro']:q['saldo_m3'] for q in rows if q['saldo_m3']>.01};demand={q['quadro']:-q['saldo_m3'] for q in rows if q['saldo_m3']<-.01};trans=[]
            while supply and demand:
                dist,fr,to=min((math.dist(centers[fr],centers[to]),fr,to) for fr in supply for to in demand);v=min(supply[fr],demand[to]);trans.append({'doador':fr,'receptor':to,'volume_geometrico_m3':v,'distancia_centros_m':dist});supply[fr]-=v;demand[to]-=v
                if supply[fr]<1e-8:del supply[fr]
                if demand[to]<1e-8:del demand[to]
            csvout(d/'transferencias.csv',trans,['doador','receptor','volume_geometrico_m3','distancia_centros_m']);cut=sum(q['corte_m3'] for q in rows);fill=sum(q['aterro_m3'] for q in rows);assert np.isclose(cut,sum(q['corte_m3'] for q in cells)) and np.isclose(fill,sum(q['aterro_m3'] for q in cells));ar=len(plots)*pw*ph*c*c
            summary.append(dict(formato=size,cenario=mode,angulo_graus=ang,corredor_m=a.gap,quadros=len(plots),area_quadros_m2=ar,area_recorte_m2=area0,area_remanescente_m2=area0-ar,ocupacao_pct=100*ar/area0,corte_m3=cut,aterro_m3=fill,saldo_m3=cut-fill,transferencia_entre_quadros_m3=sum(q['volume_geometrico_m3'] for q in trans),corte_max_m=max(q['corte_max_m'] for q in rows),aterro_max_m=max(q['aterro_max_m'] for q in rows)))
            fig,axs=plt.subplots(1,3,figsize=(14,5.8),layout='constrained');lim=max(.01,float(np.nanmax(abs(delta))));extent=(0,w*c,0,h*c)
            for ax,arr,title,cmap,vmin,vmax in zip(axs,[z,combined,delta],['DSM atual (m)','Patamares e remanescente (m)','Corte (−) / aterro (+) (m)'],['terrain','terrain','RdBu'],[stats[1],stats[1],-lim],[stats[3],stats[3],lim]):
                im=ax.imshow(arr,extent=extent,cmap=cmap,vmin=vmin,vmax=vmax);fig.colorbar(im,ax=ax,shrink=.65);ax.contour(np.isfinite(z),levels=[.5],extent=extent,origin='upper',colors='gray',linewidths=.5);ax.set_title(title);ax.set_xlabel('Eixo local (m)');ax.set_ylabel('Eixo local (m)'); rr,cc=np.where(np.isfinite(z)); ax.set_xlim(max(0,cc.min()*c-3),min(w*c,(cc.max()+1)*c+3));ax.set_ylim(max(0,(h-rr.max()-1)*c-3),min(h*c,(h-rr.min())*c+3))
                for qid,r,k,sl,v in plots:
                    ax.add_patch(Rectangle((k*c,(h-r-ph)*c),pw*c,ph*c,fill=False,edgecolor='black',lw=.7));ax.text((k+pw/2)*c,(h-r-ph/2)*c,qid,ha='center',va='center',fontsize=7,bbox=dict(facecolor='white',alpha=.72,edgecolor='none',pad=.6))
            fig.suptitle(f'{size} m | {mode} | {len(plots)} quadros | corte {cut:.1f} m³ / aterro {fill:.1f} m³\nEixo horizontal: {ang:.2f}° anti-horário desde leste UTM; remanescente sem intervenção');fig.savefig(d/'mapa.png',dpi=140);plt.close(fig);print(size,mode,len(plots),f'corte={cut:.2f} aterro={fill:.2f}',flush=True)
            # Adjacent plot differences across the provisional corridor; not designed slopes.
            transitions=[]; pos={(r,k):qid for qid,r,k,sl,v in plots}; byid={q['quadro']:q for q in rows}
            for (r,k),qid in pos.items():
                for dr,dc in [(ph+gap,0),(0,pw+gap)]:
                    other=pos.get((r+dr,k+dc))
                    if other:
                        dz=abs(byid[qid]['cota_projetada_m']-byid[other]['cota_projetada_m']);transitions.append({'quadro_a':qid,'quadro_b':other,'diferenca_cotas_m':dz,'corredor_m':a.gap,'declive_teorico_pct':100*dz/a.gap if a.gap else ''})
            csvout(d/'transicoes.csv',transitions,['quadro_a','quadro_b','diferenca_cotas_m','corredor_m','declive_teorico_pct'])
            if mode=='compensado':
                fig,ax=plt.subplots(figsize=(11,8),layout='constrained');ax.imshow(z,extent=extent,cmap='Greys',alpha=.22);rr,cc=np.where(np.isfinite(z));ax.set_xlim(cc.min()*c-3,(cc.max()+1)*c+3);ax.set_ylim((h-rr.max()-1)*c-3,(h-rr.min())*c+3);ax.set_aspect('equal');ax.set_xlabel('Eixo local (m)');ax.set_ylabel('Eixo local (m)')
                for qid,r,k,sl,v in plots:
                    q=byid[qid];net=q['saldo_m3'];color='#bc6548' if net>.01 else '#548cba' if net<-.01 else '#999999';ax.add_patch(Rectangle((k*c,(h-r-ph)*c),pw*c,ph*c,facecolor=color,alpha=.65,edgecolor='black'));ax.text((k+pw/2)*c,(h-r-ph/2)*c,f"{qid}\n{q['cota_projetada_m']:.2f} m\n{net:+.1f} m³",ha='center',va='center',fontsize=9)
                ax.set_title(f'{size} | Doador (+, terracota) / receptor (−, azul)\nSaldo de terra por quadro; cota projetada em metros');fig.savefig(d/'doadores_receptores.png',dpi=150);plt.close(fig)

    if set(overrides)-used:p.error('cotas sem quadro correspondente')
    csvout(out/'comparacao.csv',summary);meta={'dsm':a.dsm,'crs':str(crs),'area_valida_original_m2':area0,'cotas_min_p02_p50_p98_max_m':stats,'declive_plano_pct':float(np.hypot(*coef[:2])*100),'azimute_descida_graus':float(np.degrees(np.arctan2(-coef[0],-coef[1]))%360),'angulo_borda_graus':orient,'cell_m':c,'blade_m':a.blade,'gap_m':a.gap,'busca':'grade regular: maior número de quadros completos, desempate pela menor soma de desvios quadráticos. Não ótimo global.','nota':'Área remanescente mantida sem intervenção; sem taludes, canais, compactação e validação de terreno. DSM não é MDT.'};(out/'parametros.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False));print(json.dumps(meta,ensure_ascii=False))
if __name__=='__main__':main()
