#!/usr/bin/env python3
"""Planejamento topográfico exploratório de DSM métrico. Python 3.10+.
Dependências: numpy scipy rasterio matplotlib
Exemplo reproduzível: ver README ou --help.
Não substitui MDT validado, levantamento de campo e projeto hidráulico.
"""
import argparse, heapq, json
from pathlib import Path
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.features import shapes
from rasterio.warp import transform_geom
from scipy import ndimage as ndi
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import TwoSlopeNorm

N8 = [(i,j) for i in (-1,0,1) for j in (-1,0,1) if (i,j)!=(0,0)]

def drainage(z, valid, cell):
    """Priority-flood; roteamento D8 descendente, desempate por pai da inundação.
    Toda borda do raster e lacuna NoData é saída potencial (não verificada).
    """
    h,w=z.shape
    filled=z.copy()
    seen=~valid.copy()
    parent=np.full(h*w,-1,dtype=np.int64)
    edge=valid & ~ndi.binary_erosion(valid,structure=np.ones((3,3)),border_value=0)
    heap=[]
    for r,c in zip(*np.where(edge)):
        seen[r,c]=True
        heapq.heappush(heap,(float(z[r,c]),int(r*w+c)))
    order=[]
    while heap:
        level,k=heapq.heappop(heap); r,c=divmod(k,w)
        order.append(k)
        for dr,dc in N8:
            rr,cc=r+dr,c+dc
            if 0<=rr<h and 0<=cc<w and not seen[rr,cc]:
                seen[rr,cc]=True
                n=rr*w+cc
                v=max(level,float(z[rr,cc]))
                filled[rr,cc]=v
                parent[n]=k
                heapq.heappush(heap,(v,n))
    # Prefer steepest strict descent; otherwise follow the flood tree across flats.
    best=np.zeros_like(z)
    dest=parent.reshape(z.shape).copy()
    rr,cc=np.indices(z.shape)
    for dr,dc in N8:
        shifted=np.full_like(z,np.nan)
        r0,r1=max(0,-dr),min(h,h-dr); c0,c1=max(0,-dc),min(w,w-dc)
        shifted[r0:r1,c0:c1]=filled[r0+dr:r1+dr,c0+dc:c1+dc]
        grad=(filled-shifted)/(cell*np.hypot(dr,dc))
        use=valid & (grad>best)
        best[use]=grad[use]
        dest[use]=(rr[use]+dr)*w+cc[use]+dc
    # Outer edge remains free-draining; no invented external terrain.
    dest[edge]=-1
    dest=dest.ravel()
    acc=valid.ravel().astype(np.float64)
    for k in reversed(order):
        j=dest[k]
        if j>=0: acc[j]+=acc[k]
    return filled,acc.reshape(z.shape)*cell**2

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dsm")
    ap.add_argument("--out",default="planejamento")
    ap.add_argument("--cell",type=float,default=.5,help="Resolução de trabalho em metros")
    ap.add_argument("--roi",type=float,nargs=4,metavar=("XMIN","YMIN","XMAX","YMAX"),
                    help="Retângulo de intervenção no CRS do DSM; sem ROI, só diagnóstico")
    ap.add_argument("--grade",type=float,default=None,help="Declive alvo em %% na direção do plano ajustado; omitido = declive ajustado")
    ap.add_argument("--plots",type=int,nargs=2,default=[2,2],metavar=("LINHAS","COLUNAS"))
    ap.add_argument("--channel",type=float,nargs=4,metavar=("X_INI","Y_INI","X_FIM","Y_FIM"),
                    help="Canal reto, eixo de montante a jusante dentro da ROI")
    ap.add_argument("--channel-grade",type=float,default=.5,help="Declive longitudinal em %% (hipótese)")
    ap.add_argument("--channel-depth",type=float,default=.25,help="Profundidade inicial (m)")
    ap.add_argument("--channel-width",type=float,default=.5,help="Largura de fundo (m)")
    ap.add_argument("--side",type=float,default=2,help="Talude horizontal/vertical")
    ap.add_argument("--stream-area",type=float,default=200,help="Área contribuinte mínima (m²)")
    args=ap.parse_args()
    if args.cell<=0 or args.stream_area<=0 or min(args.plots)<1 or (args.grade is not None and args.grade<0):
        ap.error("Resolução, limiar e número de talhões devem ser positivos; grade não negativa.")
    if args.channel and (not args.roi or min(args.channel_depth,args.channel_width,args.channel_grade,args.side)<=0):
        ap.error("Canal exige ROI e parâmetros positivos.")
    out=Path(args.out); out.mkdir(parents=True,exist_ok=True)
    with rasterio.open(args.dsm) as src:
        if not src.crs or not src.crs.is_projected or src.crs.linear_units.lower() not in ("metre","meter","metres","meters","m"):
            raise ValueError("É necessário um CRS projetado em metros; confirme também a unidade vertical.")
        if src.transform.b or src.transform.d: raise ValueError("Raster rotacionado: reprojete primeiro.")
        crs=src.crs; bounds=src.bounds
        original_res=list(src.res); original_shape=[src.height,src.width]
        original_valid_count=0
        for _, window in src.block_windows(1):
            block=src.read(1,window=window,masked=True)
            original_valid_count+=int(np.count_nonzero(~np.ma.getmaskarray(block) & np.isfinite(block.data)))
        original_area=original_valid_count*abs(src.transform.determinant)
        from rasterio.warp import reproject
        h=int(np.ceil((bounds.top-bounds.bottom)/args.cell))
        w=int(np.ceil((bounds.right-bounds.left)/args.cell))
        if h*w>2_000_000: raise ValueError("Mais de 2 milhões de células: aumente --cell ou recorte a área.")
        t=from_origin(bounds.left,bounds.top,args.cell,args.cell)
        z=np.full((h,w),np.nan,dtype=np.float32)
        reproject(rasterio.band(src,1),z,dst_transform=t,dst_crs=crs,
                  src_nodata=src.nodata,dst_nodata=np.nan,resampling=Resampling.average)
    valid=np.isfinite(z)
    if not valid.any(): raise ValueError("Nenhuma célula válida.")
    cell=args.cell; area=cell**2
    y=t.f+(np.arange(h)+.5)*t.e; x=t.c+(np.arange(w)+.5)*t.a
    X,Y=np.meshgrid(x,y)
    extent=[t.c,t.c+w*cell,t.f-h*cell,t.f]
    def save(name,a,mask=None):
        mask=valid if mask is None else mask
        data=np.where(mask & np.isfinite(a),a,-9999).astype("float32")
        with rasterio.open(out/(name+".tif"),"w",driver="GTiff",height=h,width=w,count=1,
                           dtype="float32",crs=crs,transform=t,nodata=-9999,compress="deflate") as ds:
            ds.write(data,1)
    def plot(ax,a,title,cmap,mask=None,**kw):
        if mask is not None: a=np.where(mask,a,np.nan)
        im=ax.imshow(a,extent=extent,cmap=cmap,**kw)
        ax.set_title(title); ax.set_aspect("equal"); ax.ticklabel_format(style="plain",useOffset=False)
        ax.tick_params(labelsize=7); plt.colorbar(im,ax=ax,shrink=.74)
        return im
    # Gradients unavailable at NoData margins are left as NoData.
    dy,dx=np.gradient(z.astype(float),-cell,cell)
    slope=100*np.hypot(dx,dy)
    filled,acc=drainage(z,valid,cell)
    dep=filled-z
    save("01_dsm_trabalho",z); save("02_declividade_pct",slope)
    save("03_area_contribuinte_m2",acc); save("04_depressao_preenchimento_m",dep)
    streams=valid & (acc>=args.stream_area)
    save("05_drenagem_potencial",streams.astype(float))
    p2,p98=np.nanpercentile(z,[2,98])
    fig,axs=plt.subplots(2,2,figsize=(13,10),layout="constrained")
    plot(axs[0,0],z,"DSM de trabalho (m)","terrain",vmin=p2,vmax=p98)
    plot(axs[0,1],slope,"Declividade da superfície (%)","magma",vmin=0,vmax=20)
    plot(axs[1,0],np.log10(np.maximum(acc,area)),"log10 área contribuinte (m²)","viridis",valid)
    plot(axs[1,1],dep,"Profundidade de preenchimento (m)","Blues",vmin=0,vmax=max(.1,float(np.nanpercentile(dep,98))))
    axs[0,0].contour(X,Y,np.where(valid,z,np.nan),levels=np.arange(np.ceil(p2),p98,1),colors="k",linewidths=.35,alpha=.45)
    stats={"crs":str(crs),"resolucao_original_m":original_res,"dimensoes_originais":original_shape,
           "area_valida_original_m2":float(original_area),
           "resolucao_trabalho_m":cell,"area_valida_aproximada_m2":float(valid.sum()*area),
           "cotas_percentis_2_50_98_m":[float(v) for v in np.nanpercentile(z,[2,50,98])],
           "area_contribuinte_limiar_m2":args.stream_area,
           "aviso":"DSM inclui estruturas e vegetação; NoData/borda = saídas potenciais. Sem validação de cotas, terreno, área e exutório. Não executar obra."}
    if args.roi:
        xmin,ymin,xmax,ymax=args.roi
        if xmin>=xmax or ymin>=ymax: ap.error("ROI inválida.")
        roi=valid & (X>=xmin)&(X<xmax)&(Y>=ymin)&(Y<ymax)
        if roi.sum()<9: ap.error("ROI sem dados suficientes.")
        xx=X[roi].mean(); yy=Y[roi].mean()
        A=np.c_[X[roi]-xx,Y[roi]-yy,np.ones(roi.sum())]
        coeff=np.linalg.lstsq(A,z[roi],rcond=None)[0]
        a,b,c=coeff; natural=float(100*np.hypot(a,b))
        if args.grade is not None:
            if natural<1e-10 and args.grade>0: ap.error("Plano praticamente plano: direção de grade indefinida.")
            if natural>0: a,b=a*args.grade/natural,b*args.grade/natural
        design=np.full(z.shape,np.nan)
        design[roi]=a*(X[roi]-xx)+b*(Y[roi]-yy)+c
        before_channel=design.copy()
        labels=np.zeros(z.shape,dtype=np.int32)
        nr,nc=args.plots
        rows=np.minimum(nr-1,((ymax-Y)/(ymax-ymin)*nr).astype(int))
        cols=np.minimum(nc-1,((X-xmin)/(xmax-xmin)*nc).astype(int))
        labels[roi]=rows[roi]*nc+cols[roi]+1
        channel_mask=np.zeros_like(valid)
        channel_stats=None
        if args.channel:
            x0,y0,x1,y1=args.channel
            L=float(np.hypot(x1-x0,y1-y0))
            if L<cell: ap.error("Canal demasiado curto.")
            # eixo deve estar integralmente na ROI retangular e em células válidas.
            ss=np.linspace(0,1,int(np.ceil(L/cell))*2+1)
            rr,cc=rasterio.transform.rowcol(t,x0+ss*(x1-x0),y0+ss*(y1-y0))
            rr=np.asarray(rr); cc=np.asarray(cc)
            if (rr<0).any() or (cc<0).any() or (rr>=h).any() or (cc>=w).any() or not roi[rr,cc].all():
                ap.error("Eixo fora da ROI válida.")
            u=((X-x0)*(x1-x0)+(Y-y0)*(y1-y0))/L
            offset=np.abs((X-x0)*(y1-y0)-(Y-y0)*(x1-x0))/L
            start=a*(x0-xx)+b*(y0-yy)+c-args.channel_depth
            invert=start-u*args.channel_grade/100
            trench=invert+np.maximum(0,offset-args.channel_width/2)/args.side
            corridor=roi&(u>=0)&(u<=L)
            channel_mask=corridor&(trench<design)
            design[channel_mask]=trench[channel_mask]
            actual_axis=a*(x0+ss*(x1-x0)-xx)+b*(y0+ss*(y1-y0)-yy)+c
            depth_axis=actual_axis-(start-ss*L*args.channel_grade/100)
            channel_stats={"comprimento_m":L,"cota_fundo_inicio_m":float(start),
                 "cota_fundo_fim_m":float(start-L*args.channel_grade/100),
                 "declive_pct":args.channel_grade,"profundidade_minima_eixo_m":float(depth_axis.min()),
                 "profundidade_maxima_eixo_m":float(depth_axis.max()),
                 "escavacao_adicional_m3":float(np.nansum(before_channel-design)*area),
                 "continuidade_geometrica_eixo":bool((depth_axis>0).all()),
                 "exutorio_verificado":False}
            labels[channel_mask]=0
            save("10_canal_escavacao_m",before_channel-design,roi)
            figp,ax=plt.subplots(figsize=(10,4),layout="constrained")
            # Amostragem bilinear não necessária nesta referência; vizinho de pixel.
            ax.plot(ss*L,z[rr,cc],label="DSM atual")
            ax.plot(ss*L,actual_axis,label="Plano sem canal")
            ax.plot(ss*L,start-ss*L*args.channel_grade/100,label="Fundo teórico")
            ax.set(xlabel="Distância a partir do início (m)",ylabel="Cota (m)",title="Perfil longitudinal do canal ilustrativo")
            ax.legend(); ax.grid(alpha=.3); figp.savefig(out/"perfil_canal.png",dpi=150); plt.close(figp)
        delta=design-z
        cut=np.where(roi,np.maximum(-delta,0),np.nan); fill=np.where(roi,np.maximum(delta,0),np.nan)
        save("06_superficie_projetada",design,roi); save("07_corte_aterro_m",delta,roi)
        save("08_talhoes_id",labels,roi); save("09_plano_sem_canal",before_channel,roi)
        Vc=float(np.nansum(cut)*area); Vf=float(np.nansum(fill)*area)
        full=z.copy(); full[roi]=design[roi]
        save("11_superficie_combinada",full)
        # Raster mosaicked with unchanged outside; artificial ROI discontinuities may alter flow.
        filled2,acc2=drainage(full,valid,cell)
        save("12_area_contribuinte_projetada_m2",acc2)
        features=[]
        for geom,value in shapes(labels,mask=labels>0,transform=t):
            features.append({"type":"Feature","geometry":transform_geom(crs,"EPSG:4326",geom),
                             "properties":{"talhao":int(value)}})
        (out/"talhoes.geojson").write_text(json.dumps({"type":"FeatureCollection","features":features}),encoding="utf-8")
        if args.channel:
            geom={"type":"LineString","coordinates":[[x0,y0],[x1,y1]]}
            (out/"eixo_canal.geojson").write_text(json.dumps({"type":"FeatureCollection","features":[
                {"type":"Feature","geometry":transform_geom(crs,"EPSG:4326",geom),"properties":channel_stats}]}),encoding="utf-8")
        stats["cenario"]={"roi_crs":args.roi,"area_m2":float(roi.sum()*area),
             "declive_plano_ajustado_pct":natural,"declive_projetado_pct":float(100*np.hypot(a,b)),
             "corte_m3":Vc,"aterro_m3":Vf,"saldo_corte_menos_aterro_m3":Vc-Vf,
             "corte_maximo_m":float(np.nanmax(cut)),"aterro_maximo_m":float(np.nanmax(fill)),
             "canal":channel_stats,"talhoes":[]}
        for k in range(1,nr*nc+1):
            m=labels==k
            if m.any():
                stats["cenario"]["talhoes"].append({"id":k,"area_m2":float(m.sum()*area),
                  "cota_atual_min_m":float(z[m].min()),"cota_atual_max_m":float(z[m].max()),
                  "cota_atual_dp_m":float(z[m].std()),"cota_projetada_dp_m":float(design[m].std()),
                  "corte_m3":float(np.nansum(cut[m])*area),"aterro_m3":float(np.nansum(fill[m])*area)})
        for ax in axs.flat:
            ax.add_patch(plt.Rectangle((xmin,ymin),xmax-xmin,ymax-ymin,fill=False,edgecolor="red",linewidth=1.5))
        fig2,ax2=plt.subplots(2,2,figsize=(12,10),layout="constrained")
        zv=np.r_[z[roi],design[roi]]; lo,hi=np.percentile(zv,[1,99])
        plot(ax2[0,0],z,"Superfície atual (m)","terrain",roi,vmin=lo,vmax=hi)
        plot(ax2[0,1],design,"Superfície projetada (m)","terrain",roi,vmin=lo,vmax=hi)
        lim=max(.01,float(np.nanmax(np.abs(delta))))
        plot(ax2[1,0],delta,"Corte (−) / aterro (+), m","RdBu",roi,norm=TwoSlopeNorm(vmin=-lim,vcenter=0,vmax=lim))
        plot(ax2[1,1],labels.astype(float),"Talhões geométricos (0 = canal)","tab20",roi,vmin=0,vmax=max(1,nr*nc))
        for ax in ax2.flat:
            ax.set_xlim(xmin,xmax); ax.set_ylim(ymin,ymax)
            if args.channel: ax.plot([x0,x1],[y0,y1],"k--",lw=1)
        fig2.savefig(out/"cenario.png",dpi=160); plt.close(fig2)
        fig3,ax3=plt.subplots(1,2,figsize=(12,5),layout="constrained")
        vmax=float(np.log10(max(acc.max(),acc2.max(),area)))
        for ax,aa,title in zip(ax3,[acc,acc2],["Atual","Projetada (bordas artificiais)"]):
            plot(ax,np.log10(np.maximum(aa,area)),title+" — log10 área (m²)","viridis",valid,vmin=np.log10(area),vmax=vmax)
            ax.set_xlim(xmin-10,xmax+10); ax.set_ylim(ymin-10,ymax+10)
        fig3.savefig(out/"drenagem_comparada.png",dpi=150); plt.close(fig3)
    fig.savefig(out/"diagnostico.png",dpi=160); plt.close(fig)
    (out/"resumo.json").write_text(json.dumps(stats,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps(stats,indent=2,ensure_ascii=False))
if __name__=="__main__": main()
