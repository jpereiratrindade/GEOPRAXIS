#!/usr/bin/env python3
"""Referência geométrica de corte/aterro em quadros planos. Não é projeto executivo."""
import argparse, csv, json, math
from pathlib import Path
import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import reproject, transform_geom
from rasterio.enums import Resampling
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import TwoSlopeNorm
from matplotlib.patches import Rectangle

def csvwrite(path, rows, fields):
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('dsm'); p.add_argument('--out',default='resultados/quadros')
    p.add_argument('--roi',nargs=4,type=float,default=[783980,6527840,784025,6527885],metavar=('XMIN','YMIN','XMAX','YMAX'))
    p.add_argument('--cell',type=float,default=.2); p.add_argument('--blade',type=float,default=.8)
    p.add_argument('--gap',type=float,default=.8,help='Corredor ilustrativo entre quadros; não dimensiona canal/acesso')
    p.add_argument('--tolerance',type=float,default=.02,help='Faixa visual de referência em m, não precisão do levantamento')
    p.add_argument('--sizes',nargs='+',default=['18x18','15x22'],help='Largura x comprimento, separados por espaço')
    p.add_argument('--cotas',type=Path,help='CSV com colunas formato,quadro,cota_m; aplica cenário personalizado quando completo para um formato')
    a=p.parse_args(); x0,y0,x1,y1=a.roi; c=a.cell
    if min(c,a.blade,a.tolerance)<=0 or a.gap<0 or x1<=x0 or y1<=y0: p.error('Parâmetros inválidos')
    def pixels(v):
        n=round(v/c)
        if not math.isclose(n*c,v,abs_tol=1e-7): p.error(f'{v} m precisa ser múltiplo da resolução {c} m')
        return n
    h,w=pixels(y1-y0),pixels(x1-x0); bp=pixels(a.blade); gp=pixels(a.gap)
    if h*w>5_000_000 or min(h,w,bp)<1: p.error('ROI/resolução inválida ou grande demais')
    t=from_origin(x0,y1,c,c); area=c*c
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True)
    with rasterio.open(a.dsm) as src:
        if not src.crs or not src.crs.is_projected or src.crs.linear_units.lower() not in ('metre','meter','metres','meters','m'): p.error('DSM deve estar em CRS projetado em metros')
        crs=src.crs; z=np.full((h,w),np.nan,dtype='float64')
        reproject(rasterio.band(src,1),z,dst_transform=t,dst_crs=crs,src_nodata=src.nodata,dst_nodata=np.nan,resampling=Resampling.average)
    def raster(path,v):
        with rasterio.open(path,'w',driver='GTiff',height=h,width=w,count=1,dtype='float32',crs=crs,transform=t,nodata=-9999,compress='deflate') as f:
            f.write(np.where(np.isfinite(v),v,-9999).astype('float32'),1)
    raster(out/'dsm_roi.tif',z)
    overrides={}
    if a.cotas:
        with a.cotas.open(encoding='utf-8',newline='') as f:
            for row in csv.DictReader(f):
                k=(row['formato'],row['quadro']); v=float(row['cota_m'])
                if k in overrides or not math.isfinite(v): p.error('Cota duplicada ou inválida')
                overrides[k]=v
    summary=[]; seen=set(); ext=(x0,x1,y0,y1)
    for size in a.sizes:
        width,length=map(float,size.lower().split('x')); pw,pl=pixels(width),pixels(length)
        if min(pw,pl)<1: p.error('Dimensão inválida')
        plots=[]; rejected=[]
        for r in range(0,h-pl+1,pl+gp):
            for col in range(0,w-pw+1,pw+gp):
                qid=f'Q{len(plots)+len(rejected)+1:02d}'; sl=np.s_[r:r+pl,col:col+pw]
                if not np.isfinite(z[sl]).all(): rejected.append(qid); continue
                plots.append((qid,r,col,sl,float(z[sl].mean())))
        folder=out/size; folder.mkdir(exist_ok=True)
        if not plots:
            print(f'{size}: nenhum quadro integralmente coberto; rejeitados {rejected}'); continue
        common=float(np.mean([q[4] for q in plots])); modes={'independente':{q[0]:q[4] for q in plots},'cota_comum':{q[0]:common for q in plots}}
        local={qid:overrides[(size,qid)] for qid, *_ in plots if (size,qid) in overrides}; seen.update((size,k) for k in local)
        if local:
            if len(local)!=len(plots): p.error(f'Cotas personalizadas incompletas para {size}')
            modes['personalizado']=local
        csvwrite(folder/'cotas_referencia.csv',[{'formato':size,'quadro':q[0],'cota_m':f'{q[4]:.6f}'} for q in plots],['formato','quadro','cota_m'])
        for mode,levels in modes.items():
            d=folder/mode; d.mkdir(exist_ok=True)
            target=np.full_like(z,np.nan); ids=np.full_like(z,np.nan); rows=[]; strips=[]; features=[]; centers={}
            def volumes(delta): return float(np.maximum(-delta,0).sum()*area),float(np.maximum(delta,0).sum()*area)
            for i,(qid,r,col,sl,mean) in enumerate(plots,1):
                level=levels[qid]; target[sl]=level; ids[sl]=i; diff=level-z[sl]; cut,fill=volumes(diff); net=cut-fill
                kind='DOADOR' if net>.01 else 'RECEPTOR' if net<-.01 else 'EQUILIBRADO'
                left=x0+col*c; top=y1-r*c; right=left+width; bottom=top-length; centers[qid]=((left+right)/2,(top+bottom)/2)
                row={'quadro':qid,'area_m2':width*length,'cota_media_m':mean,'cota_projetada_m':level,'corte_m3':cut,'aterro_m3':fill,'saldo_m3':net,'classe':kind,'corte_max_m':float(np.maximum(-diff,0).max()),'aterro_max_m':float(np.maximum(diff,0).max()),'area_corte_m2':float((diff < -a.tolerance).sum()*area),'area_aterro_m2':float((diff > a.tolerance).sum()*area),'centro_x_m':centers[qid][0],'centro_y_m':centers[qid][1]}
                rows.append(row)
                poly={'type':'Polygon','coordinates':[[[left,top],[right,top],[right,bottom],[left,bottom],[left,top]]]}
                features.append({'type':'Feature','geometry':transform_geom(crs,'EPSG:4326',poly),'properties':row})
                for j,start in enumerate(range(0,pw,bp),1):
                    end=min(start+bp,pw); dd=diff[:,start:end]; cu,fi=volumes(dd)
                    strips.append({'quadro':qid,'faixa':j,'largura_m':(end-start)*c,'comprimento_m':length,'x_centro_m':left+(start+end)*c/2,'y_inicio_m':top,'y_fim_m':bottom,'corte_m3':cu,'aterro_m3':fi,'saldo_m3':cu-fi})
            delta=target-z; raster(d/'cota_projetada.tif',target); raster(d/'corte_aterro_m.tif',delta); raster(d/'quadros_id.tif',ids)
            raster(d/'superficie_combinada.tif',np.where(np.isfinite(target),target,z))
            csvwrite(d/'quadros.csv',rows,list(rows[0])); csvwrite(d/'faixas_madal.csv',strips,list(strips[0]))
            (d/'quadros.geojson').write_text(json.dumps({'type':'FeatureCollection','features':features},ensure_ascii=False),encoding='utf-8')
            # Greedy nearest-pair net compensation; geometric balance only, not haul routing/optimization.
            supply={r['quadro']:r['saldo_m3'] for r in rows if r['saldo_m3']>.01}; demand={r['quadro']:-r['saldo_m3'] for r in rows if r['saldo_m3']<-.01}; transfers=[]
            while supply and demand:
                dist,fr,to=min((math.dist(centers[fr],centers[to]),fr,to) for fr in supply for to in demand)
                vol=min(supply[fr],demand[to]); transfers.append({'doador':fr,'receptor':to,'volume_geometrico_m3':vol,'distancia_centros_m':dist})
                supply[fr]-=vol; demand[to]-=vol
                if supply[fr]<1e-8: del supply[fr]
                if demand[to]<1e-8: del demand[to]
            csvwrite(d/'transferencias.csv',transfers,['doador','receptor','volume_geometrico_m3','distancia_centros_m'])
            cut=sum(r['corte_m3'] for r in rows); fill=sum(r['aterro_m3'] for r in rows)
            summary.append({'formato':size,'cenario':mode,'quadros':len(rows),'area_m2':sum(r['area_m2'] for r in rows),'corte_m3':cut,'aterro_m3':fill,'saldo_m3':cut-fill,'transferencia_entre_quadros_m3':sum(r['volume_geometrico_m3'] for r in transfers),'corte_max_m':max(r['corte_max_m'] for r in rows),'aterro_max_m':max(r['aterro_max_m'] for r in rows),'quadros_rejeitados':';'.join(rejected)})
            fig,axs=plt.subplots(1,3,figsize=(15,5),layout='constrained')
            lo,hi=np.nanpercentile(np.r_[z.ravel(),target.ravel()],[1,99]); lim=max(.01,float(np.nanmax(np.abs(delta))))
            for ax,v,title,cmap,kw in zip(axs,[z,target,delta],['DSM atual (m)','Cota projetada (m)','Corte (−) / aterro (+), m'],['terrain','terrain','RdBu'],[{'vmin':lo,'vmax':hi},{'vmin':lo,'vmax':hi},{'norm':TwoSlopeNorm(vmin=-lim,vcenter=0,vmax=lim)}]):
                im=ax.imshow(v,extent=ext,cmap=cmap,**kw); fig.colorbar(im,ax=ax,shrink=.7); ax.set_title(title); ax.set_aspect('equal'); ax.ticklabel_format(style='plain',useOffset=False); ax.tick_params(labelsize=7)
                for qid,r,col,sl,mean in plots:
                    left=x0+col*c; top=y1-r*c; ax.add_patch(Rectangle((left,top-length),width,length,fill=False,edgecolor='black',linewidth=.8)); ax.text(left+width/2,top-length/2,qid,ha='center',va='center',fontsize=9,bbox={'facecolor':'white','alpha':.8,'edgecolor':'none'})
                    if ax is axs[2]:
                        for k in range(bp,pw,bp): ax.plot([left+k*c]*2,[top-length,top],color='black',alpha=.3,lw=.35)
            fig.suptitle(f'{size} m | {mode} | Corte {cut:.1f} m³ / aterro {fill:.1f} m³'); fig.savefig(d/'mapa.png',dpi=150); plt.close(fig)
            print(size,mode,len(rows),f'corte={cut:.2f} aterro={fill:.2f}')
    if set(overrides)-seen: p.error(f'Cotas sem quadro correspondente: {set(overrides)-seen}')
    if not summary: p.error('Nenhum cenário válido')
    csvwrite(out/'comparacao.csv',summary,list(summary[0])); (out/'parametros.json').write_text(json.dumps({'roi':a.roi,'crs':str(crs),'cell':c,'blade':a.blade,'gap':a.gap,'tolerance_visual':a.tolerance,'orientacao':'eixos UTM, faixas norte-sul','dsm':str(a.dsm),'nota':'DSM não é MDT. Sem taludes, canais, empolamento, compactação, sobreposição real da lâmina ou precisão vertical validada. Quadros sem dados são rejeitados.'},indent=2,ensure_ascii=False),encoding='utf-8')
if __name__=='__main__': main()
