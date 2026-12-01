'use strict';
(() => {
 const canvas=$('#gis-canvas'), ctx=canvas.getContext('2d'), layers=[];
 let extent=null, drag=null, loading=false;
 const project=([lon,lat])=>[6378137*lon*Math.PI/180,6378137*Math.log(Math.tan(Math.PI/4+Math.max(-85.05,Math.min(85.05,lat))*Math.PI/360))];
 function coords(g){if(!g)return [];if(g.type==='GeometryCollection')return g.geometries.flatMap(coords);const out=[];function walk(c){if(typeof c[0]==='number')out.push(project(c));else c.forEach(walk);}walk(g.coordinates);return out;}
 function features(data){return data.type==='FeatureCollection'?data.features:data.type==='Feature'?[data]:[{geometry:data,properties:{}}];}
 function fit(){const bounds=layers.filter(l=>l.visible).map(l=>l.bounds);if(!bounds.length){extent=null;draw();return;}extent=[Math.min(...bounds.map(b=>b[0])),Math.min(...bounds.map(b=>b[1])),Math.max(...bounds.map(b=>b[2])),Math.max(...bounds.map(b=>b[3]))];const cx=(extent[0]+extent[2])/2,cy=(extent[1]+extent[3])/2;let w=Math.max(extent[2]-extent[0],1)*1.1,h=Math.max(extent[3]-extent[1],1)*1.1;w=Math.max(w,h*canvas.width/canvas.height);h=w*canvas.height/canvas.width;extent=[cx-w/2,cy-h/2,cx+w/2,cy+h/2];draw();}
 const screen=p=>[(p[0]-extent[0])/(extent[2]-extent[0])*canvas.width,(extent[3]-p[1])/(extent[3]-extent[1])*canvas.height];
 const world=(x,y)=>[extent[0]+x/canvas.width*(extent[2]-extent[0]),extent[3]-y/canvas.height*(extent[3]-extent[1])];
 function geometry(g){if(!g)return;if(g.type==='GeometryCollection'){g.geometries.forEach(geometry);return;}const line=(points,close=false)=>{points.forEach((p,i)=>{const q=screen(project(p));i?ctx.lineTo(...q):ctx.moveTo(...q);});if(close)ctx.closePath();};ctx.beginPath();switch(g.type){case 'Point':{const p=screen(project(g.coordinates));ctx.arc(...p,5,0,Math.PI*2);break;}case 'MultiPoint':g.coordinates.forEach(p=>{const q=screen(project(p));ctx.moveTo(q[0]+5,q[1]);ctx.arc(...q,5,0,Math.PI*2);});break;case 'LineString':line(g.coordinates);break;case 'MultiLineString':g.coordinates.forEach(p=>line(p));break;case 'Polygon':g.coordinates.forEach(p=>line(p,true));break;case 'MultiPolygon':g.coordinates.forEach(p=>p.forEach(r=>line(r,true)));break;}if(g.type.includes('Polygon')||g.type.includes('Point'))ctx.fill('evenodd');ctx.stroke();}
 function draw(){ctx.clearRect(0,0,canvas.width,canvas.height);if(!extent)return;for(const l of layers){if(!l.visible)continue;ctx.globalAlpha=l.opacity;if(l.kind==='raster'){const a=screen([l.bounds[0],l.bounds[3]]),b=screen([l.bounds[2],l.bounds[1]]);ctx.drawImage(l.img,...a,b[0]-a[0],b[1]-a[1]);}else{ctx.strokeStyle='#ffbf47';ctx.fillStyle='#ffbf4730';ctx.lineWidth=2;l.features.forEach(f=>geometry(f.geometry));}}ctx.globalAlpha=1;}
 function list(){
  const box=$('#gis-layers');box.replaceChildren();
  layers.forEach((l,i)=>{
   const row=document.createElement('div');row.className='gis-layer';
   const visible=document.createElement('input');visible.type='checkbox';visible.checked=l.visible;
   visible.setAttribute('aria-label',`Mostrar ${l.name}`);
   visible.onchange=()=>{l.visible=visible.checked;row.classList.toggle('gis-layer-muted',!l.visible);draw();};
   const details=document.createElement('div');details.className='gis-layer-details';
   const label=document.createElement('span');
   const scales={auto:'escala automática',percentile:'percentis 2–98',symmetric:'simétrica em zero'};
   label.textContent=`${l.name}${l.kind==='raster'?` · banda ${l.ref.band} · ${scales[l.scale]||scales.auto} · ${l.crs}`:''}`;
   details.append(label);
   if(l.kind==='raster'&&l.legend){
    const legend=document.createElement('div');legend.className='gis-legend';
    legend.setAttribute('role','img');
    legend.setAttribute('aria-label',`Legenda de ${l.name}: ${fmt(l.min,3)} a ${fmt(l.max,3)}${l.legend.zero_centered?', zero no centro':''}`);
    const bar=document.createElement('div');bar.className='gis-legend-bar';
    bar.style.background=`linear-gradient(to right, ${l.legend.colors.join(',')})`;
    const ticks=document.createElement('div');ticks.className='gis-legend-labels';
    const values=l.legend.constant?[l.min]:l.legend.zero_centered?[l.min,0,l.max]:[l.min,l.max];
    values.forEach(v=>{const tick=document.createElement('span');tick.textContent=fmt(v,3);ticks.append(tick);});
    if(l.legend.constant)ticks.classList.add('gis-legend-constant');
    const caption=document.createElement('small');
    caption.textContent=l.legend.constant?'Valor constante':l.legend.zero_centered?(l.legend.palette==='RdBu'?'Vermelho: negativo · Branco: zero · Azul: positivo':'Valores da banda · zero no centro'):'Valores da banda · mínimo → máximo';
    legend.append(bar,ticks,caption);details.append(legend);
   }
   const opacity=document.createElement('input');opacity.type='range';opacity.min=0;opacity.max=1;opacity.step=.05;opacity.value=l.opacity;
   opacity.setAttribute('aria-label',`Opacidade ${l.name}`);opacity.oninput=()=>{l.opacity=Number(opacity.value);draw();};
   const remove=document.createElement('button');remove.textContent='Remover';remove.className='text-button';
   remove.onclick=()=>{layers.splice(i,1);list();draw();};row.append(visible,details,opacity,remove);box.append(row);
  });
 }
 async function sources(){try{const images=await api('/api/images'), jobs=await api('/api/jobs');const select=$('#gis-source');select.replaceChildren(new Option('Selecione uma camada',''));images.forEach(i=>select.add(new Option(`Entrada · ${i.name}`,JSON.stringify({path:i.path}))));const details=await Promise.all(jobs.map(j=>api(`/api/jobs/${encodeURIComponent(j.id)}`)));details.forEach(j=>(j.files||[]).filter(f=>/\.(tiff?|geojson)$/i.test(f)).forEach(f=>select.add(new Option(`${j.id} · ${f}`,JSON.stringify({job:j.id,file:f})))));}catch(e){$('#gis-status').textContent=e.message;}}
 $('#gis-add').onclick=async()=>{if(loading)return;loading=true;$('#gis-add').disabled=true;$('#gis-status').textContent='Carregando camada…';try{const path=$('#gis-path').value.trim();const ref=path?{path}:JSON.parse($('#gis-source').value||'null');if(!ref)throw new Error('Selecione uma camada ou informe um caminho.');ref.band=Number($('#gis-band').value);ref.palette=$('#gis-palette').value;ref.scale=$('#gis-scale').value;const l=await api('/api/viewer',{method:'POST',body:JSON.stringify(ref)});l.ref=ref;l.visible=true;l.opacity=1;if(l.kind==='raster'){l.img=new Image();l.img.src=l.image;await l.img.decode();}else{l.features=features(l.data);const points=l.features.flatMap(f=>coords(f.geometry));if(!points.length)throw new Error('Vetor sem geometrias.');l.bounds=points.reduce((b,p)=>[Math.min(b[0],p[0]),Math.min(b[1],p[1]),Math.max(b[2],p[0]),Math.max(b[3],p[1])],[Infinity,Infinity,-Infinity,-Infinity]);}layers.push(l);list();fit();$('#gis-status').textContent='Camada adicionada. Clique no mapa para consultar.';}catch(e){$('#gis-status').textContent=e.message;}finally{loading=false;$('#gis-add').disabled=false;}};
 $('#gis-source').onchange=()=>{$('#gis-path').value='';};$('#gis-fit').onclick=fit;$('#gis-clear').onclick=()=>{layers.length=0;list();fit();$('#gis-info').textContent='Nenhuma consulta.';};
 function zoom(factor,x=canvas.width/2,y=canvas.height/2){if(!extent)return;const p=world(x,y);extent=[p[0]+(extent[0]-p[0])*factor,p[1]+(extent[1]-p[1])*factor,p[0]+(extent[2]-p[0])*factor,p[1]+(extent[3]-p[1])*factor];draw();}
 $('#gis-in').onclick=()=>zoom(.75);$('#gis-out').onclick=()=>zoom(1.33);
 const position=e=>{const r=canvas.getBoundingClientRect();return [(e.clientX-r.left)*canvas.width/r.width,(e.clientY-r.top)*canvas.height/r.height];};
 canvas.onwheel=e=>{e.preventDefault();zoom(e.deltaY>0?1.2:1/1.2,...position(e));};
 canvas.onpointerdown=e=>{if(!extent)return;canvas.setPointerCapture(e.pointerId);drag={p:position(e),extent:[...extent],moved:false};};
 canvas.onpointermove=e=>{if(!drag)return;const p=position(e),dx=p[0]-drag.p[0],dy=p[1]-drag.p[1];if(Math.hypot(dx,dy)>4)drag.moved=true;const b=drag.extent,x=dx/canvas.width*(b[2]-b[0]),y=dy/canvas.height*(b[3]-b[1]);extent=[b[0]-x,b[1]+y,b[2]-x,b[3]+y];draw();};
 canvas.onpointercancel=()=>{drag=null;};
 canvas.onpointerup=async e=>{if(!drag)return;const moved=drag.moved;drag=null;if(moved)return;const pixel=position(e),p=world(...pixel),lines=[`EPSG:3857 · X ${fmt(p[0])} · Y ${fmt(p[1])}`];for(const l of layers.filter(l=>l.visible)){if(l.kind==='raster'){try{const v=await api('/api/viewer/sample',{method:'POST',body:JSON.stringify({...l.ref,x:p[0],y:p[1]})});lines.push(`${l.name}: ${v.value===null?'Sem dados':fmt(v.value,4)}`);}catch(err){lines.push(err.message);}}else{for(const f of l.features){ctx.save();ctx.lineWidth=10;geometry(f.geometry);if(ctx.isPointInPath(...pixel,'evenodd')||ctx.isPointInStroke(...pixel))lines.push(`${l.name}: ${JSON.stringify(f.properties,null,2)}`);ctx.restore();}}}draw();$('#gis-info').textContent=lines.join('\n');};
 canvas.onkeydown=e=>{if(['+','=','-'].includes(e.key)){e.preventDefault();zoom(e.key==='-'?1.3:1/1.3);}else if(extent&&['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();const dx=(extent[2]-extent[0])*.1*(e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0),dy=(extent[3]-extent[1])*.1*(e.key==='ArrowDown'?-1:e.key==='ArrowUp'?1:0);extent=extent.map((v,i)=>v+(i%2?dy:dx));draw();}};
 new ResizeObserver(()=>{const w=canvas.clientWidth;if(!w)return;canvas.width=w;canvas.height=540;draw();}).observe(canvas);
 window.addEventListener('hashchange',()=>{if(location.hash==='#visualizador')sources();});sources();
})();
