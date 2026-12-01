'use strict';
(() => {
 const canvas=$('#gis-canvas'), ctx=canvas.getContext('2d'), layers=[];
 let extent=null, drag=null, loading=false, pendingRef=null;
 const edit={features:[],selected:null,parents:[],undo:[],metrics:null,serial:0,timer:null,busy:false,counter:0};
 let draftLayer=null, editDrag=null;
 const project=([lon,lat])=>[6378137*lon*Math.PI/180,6378137*Math.log(Math.tan(Math.PI/4+Math.max(-85.05,Math.min(85.05,lat))*Math.PI/360))];
 function coords(g){if(!g)return [];if(g.type==='GeometryCollection')return g.geometries.flatMap(coords);const out=[];function walk(c){if(typeof c[0]==='number')out.push(project(c));else c.forEach(walk);}walk(g.coordinates);return out;}
 function features(data){return data.type==='FeatureCollection'?data.features:data.type==='Feature'?[data]:[{geometry:data,properties:{}}];}
 function fit(){const bounds=layers.filter(l=>l.visible).map(l=>l.bounds);if(!bounds.length){extent=null;draw();return;}extent=[Math.min(...bounds.map(b=>b[0])),Math.min(...bounds.map(b=>b[1])),Math.max(...bounds.map(b=>b[2])),Math.max(...bounds.map(b=>b[3]))];const cx=(extent[0]+extent[2])/2,cy=(extent[1]+extent[3])/2;let w=Math.max(extent[2]-extent[0],1)*1.1,h=Math.max(extent[3]-extent[1],1)*1.1;w=Math.max(w,h*canvas.width/canvas.height);h=w*canvas.height/canvas.width;extent=[cx-w/2,cy-h/2,cx+w/2,cy+h/2];draw();}
 const screen=p=>[(p[0]-extent[0])/(extent[2]-extent[0])*canvas.width,(extent[3]-p[1])/(extent[3]-extent[1])*canvas.height];
 const world=(x,y)=>[extent[0]+x/canvas.width*(extent[2]-extent[0]),extent[3]-y/canvas.height*(extent[3]-extent[1])];
 function geometry(g,radius=4){if(!g)return;if(g.type==='GeometryCollection'){g.geometries.forEach(geometry);return;}const line=(points,close=false)=>{points.forEach((p,i)=>{const q=screen(project(p));i?ctx.lineTo(...q):ctx.moveTo(...q);});if(close)ctx.closePath();};ctx.beginPath();switch(g.type){case 'Point':{const p=screen(project(g.coordinates));ctx.arc(...p,radius,0,Math.PI*2);break;}case 'MultiPoint':g.coordinates.forEach(p=>{const q=screen(project(p));ctx.moveTo(q[0]+radius,q[1]);ctx.arc(...q,radius,0,Math.PI*2);});break;case 'LineString':line(g.coordinates);break;case 'MultiLineString':g.coordinates.forEach(p=>line(p));break;case 'Polygon':g.coordinates.forEach(p=>line(p,true));break;case 'MultiPolygon':g.coordinates.forEach(p=>p.forEach(r=>line(r,true)));break;}if(g.type.includes('Polygon')||g.type.includes('Point'))ctx.fill('evenodd');ctx.stroke();}
 function draw(){ctx.clearRect(0,0,canvas.width,canvas.height);if(!extent)return;for(const l of [...layers.filter(l=>l.kind==='raster'),...layers.filter(l=>l.kind==='vector')]){if(!l.visible)continue;ctx.globalAlpha=l.opacity;if(l.kind==='raster'){const a=screen([l.bounds[0],l.bounds[3]]),b=screen([l.bounds[2],l.bounds[1]]);ctx.drawImage(l.img,...a,b[0]-a[0],b[1]-a[1]);}else{ctx.strokeStyle=l.color||'#ffbf47';ctx.fillStyle=(l.color||'#ffbf47')+'30';ctx.lineWidth=2;l.features.forEach(f=>{const selected=l.isDraft&&f.id===edit.selected;ctx.strokeStyle=selected?'#ffffff':l.isDraft&&f.properties.editor_state==='CONFLITO'?'#ff6d6d':l.isDraft&&f.properties.editor_state==='RESSALVA'?'#ffbf47':l.color||'#ffbf47';ctx.fillStyle=(l.color||'#ffbf47')+'30';ctx.lineWidth=selected?4:2;geometry(f.geometry,l.features.length>500?1.5:4);if(l.showLabels!==false){const b=boundsOf([f]),p=screen([(b[0]+b[2])/2,(b[1]+b[3])/2]);ctx.font='bold 11px sans-serif';ctx.textAlign='center';ctx.lineWidth=3;ctx.strokeStyle='#102b3c';ctx.fillStyle='#ffffff';const text=String(l.isDraft?f.id:f.properties?.quadro||f.properties?.nome||f.id||'');ctx.strokeText(text,...p);ctx.fillText(text,...p);}});}}ctx.globalAlpha=1;}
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
   if(l.kind==='vector'){
    const color=document.createElement('input');color.type='color';color.value=l.color||'#ffbf47';color.setAttribute('aria-label',`Cor de ${l.name}`);color.oninput=()=>{l.color=color.value;draw();};details.append(color);
    const labels=document.createElement('label');labels.className='gis-vector-labels';const check=document.createElement('input');check.type='checkbox';check.checked=l.showLabels!==false;check.onchange=()=>{l.showLabels=check.checked;draw();};labels.append(check,document.createTextNode('Rótulos'));details.append(labels);
    if(!l.isDraft){const copy=document.createElement('button');copy.className='button outline';copy.textContent='Editar cópia';copy.onclick=()=>addToDraft(l);details.append(copy);}
   }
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
   remove.onclick=()=>{layers.splice(i,1);if(l.isDraft){edit.features=[];edit.selected=null;draftLayer=null;dirty();}list();updateRasters();draw();};row.append(visible,details,opacity,remove);box.append(row);
  });
 }
 async function sources(){try{const [images,jobs,drafts]=await Promise.all([api('/api/images'),api('/api/jobs'),api('/api/editor/drafts')]);const select=$('#gis-source');select.replaceChildren(new Option('Selecione uma camada',''));images.forEach(i=>select.add(new Option(`Entrada · ${i.name}`,JSON.stringify({path:i.path}))));drafts.forEach(d=>select.add(new Option(d.name,JSON.stringify({path:d.path}))));const details=await Promise.all(jobs.map(j=>api(`/api/jobs/${encodeURIComponent(j.id)}`)));details.forEach(j=>(j.files||[]).filter(f=>/\.(tiff?|geojson|shp|zip|csv)$/i.test(f)).forEach(f=>select.add(new Option(`${j.id} · ${f}`,JSON.stringify({job:j.id,file:f})))));}catch(e){$('#gis-status').textContent=e.message;}}
 function currentRef(){
  const path=$('#gis-path').value.trim();
  const ref=path?{path}:JSON.parse($('#gis-source').value||'null');
  if(!ref)throw new Error('Selecione uma camada ou informe um caminho.');
  return {...ref,band:Number($('#gis-band').value),palette:$('#gis-palette').value,scale:$('#gis-scale').value,vector_crs:$('#gis-vector-crs').value.trim()||undefined,csv_format:$('#gis-csv-format').value.trim()||undefined};
 }
 async function openLayer(){
  try{pendingRef=currentRef();}catch(e){$('#gis-status').textContent=e.message;return;}
  if(loading)return;
  loading=true;$('#gis-add').disabled=true;
  try{
   while(pendingRef){
    const ref=pendingRef;pendingRef=null;
    $('#gis-status').textContent='Carregando camada…';
    try{
     const existing=layers.find(l=>JSON.stringify(l.ref)===JSON.stringify(ref));
     let l=existing;
     if(existing){existing.visible=true;list();fit();}
     else{l=await api('/api/viewer',{method:'POST',body:JSON.stringify(ref)});await addLayer(l,ref);}
     $('#gis-status').textContent=`Camada exibida e enquadrada: ${l.name}. Clique no mapa para consultar.`;
    }catch(e){$('#gis-status').textContent=e.message;}
   }
  }finally{loading=false;$('#gis-add').disabled=false;}
 }
 $('#gis-add').onclick=openLayer;
 $('#gis-source').onchange=()=>{$('#gis-path').value='';if($('#gis-source').value)openLayer();};$('#gis-fit').onclick=fit;$('#gis-clear').onclick=()=>{layers.length=0;draftLayer=null;edit.features=[];edit.parents=[];edit.selected=null;dirty();list();updateRasters();fit();$('#gis-info').textContent='Nenhuma consulta.';};
 function zoom(factor,x=canvas.width/2,y=canvas.height/2){if(!extent)return;const p=world(x,y);extent=[p[0]+(extent[0]-p[0])*factor,p[1]+(extent[1]-p[1])*factor,p[0]+(extent[2]-p[0])*factor,p[1]+(extent[3]-p[1])*factor];draw();}
 $('#gis-in').onclick=()=>zoom(.75);$('#gis-out').onclick=()=>zoom(1.33);
 const position=e=>{const r=canvas.getBoundingClientRect();return [(e.clientX-r.left)*canvas.width/r.width,(e.clientY-r.top)*canvas.height/r.height];};
 canvas.onwheel=e=>{e.preventDefault();zoom(e.deltaY>0?1.2:1/1.2,...position(e));};
 canvas.onpointerdown=e=>{if(!extent)return;canvas.setPointerCapture(e.pointerId);drag={p:position(e),extent:[...extent],moved:false};};
 canvas.onpointermove=e=>{if(!drag)return;const p=position(e),dx=p[0]-drag.p[0],dy=p[1]-drag.p[1];if(Math.hypot(dx,dy)>4)drag.moved=true;const b=drag.extent,x=dx/canvas.width*(b[2]-b[0]),y=dy/canvas.height*(b[3]-b[1]);extent=[b[0]-x,b[1]+y,b[2]-x,b[3]+y];draw();};
 canvas.onpointercancel=()=>{drag=null;};
 canvas.onpointerup=async e=>{if(!drag)return;const moved=drag.moved;drag=null;if(moved)return;const pixel=position(e),p=world(...pixel),lines=[`EPSG:3857 · X ${fmt(p[0])} · Y ${fmt(p[1])}`];for(const l of layers.filter(l=>l.visible)){if(l.kind==='raster'){try{const v=await api('/api/viewer/sample',{method:'POST',body:JSON.stringify({...l.ref,x:p[0],y:p[1]})});lines.push(`${l.name}: ${v.value===null?'Sem dados':fmt(v.value,4)}`);}catch(err){lines.push(err.message);}}else{for(const f of l.features){ctx.save();ctx.lineWidth=10;geometry(f.geometry);if(ctx.isPointInPath(...pixel,'evenodd')||ctx.isPointInStroke(...pixel))lines.push(`${l.name}: ${JSON.stringify(f.properties,null,2)}`);ctx.restore();}}}draw();$('#gis-info').textContent=lines.join('\n');};
 canvas.onkeydown=e=>{if(['+','=','-'].includes(e.key)){e.preventDefault();zoom(e.key==='-'?1.3:1/1.3);}else if(extent&&['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();const dx=(extent[2]-extent[0])*.1*(e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0),dy=(extent[3]-extent[1])*.1*(e.key==='ArrowDown'?-1:e.key==='ArrowUp'?1:0);extent=extent.map((v,i)=>v+(i%2?dy:dx));draw();}};
 new ResizeObserver(()=>{const w=canvas.clientWidth;if(!w)return;if(extent){const cx=(extent[0]+extent[2])/2,width=(extent[3]-extent[1])*w/540;extent=[cx-width/2,extent[1],cx+width/2,extent[3]];}canvas.width=w;canvas.height=540;draw();}).observe(canvas);
 // Editor: as camadas de origem permanecem imutáveis; só cópias entram no rascunho.
 const clone=v=>JSON.parse(JSON.stringify(v));
 const issueNames={SOBREPOSICAO:'Sobreposição',CORREDOR_INSUFICIENTE:'Corredor insuficiente',FORA_DO_RASTER:'Fora do raster',NODATA:'Sem dados em parte do quadro',SEM_PIXELS_VALIDOS:'Sem pixels válidos',CORREDOR_NO_LIMITE_DO_CSV:'Corredor no limite do arredondamento do CSV'};
 const unproject=([x,y])=>[x/6378137*180/Math.PI,(2*Math.atan(Math.exp(y/6378137))-Math.PI/2)*180/Math.PI];
 function boundsOf(fs){const ps=fs.flatMap(f=>coords(f.geometry));return ps.reduce((b,p)=>[Math.min(b[0],p[0]),Math.min(b[1],p[1]),Math.max(b[2],p[0]),Math.max(b[3],p[1])],[Infinity,Infinity,-Infinity,-Infinity]);}
 async function addLayer(l,ref){
  l.ref=ref;l.visible=true;l.opacity=1;l.uid=crypto.randomUUID();
  const sourceName=ref.file||ref.path||'';if(l.kind==='vector'&&/^(quadros|celulas_madal|faixas_madal)\.(csv|geojson)$/i.test(l.name)&&sourceName.endsWith(l.name))l.name=sourceName.split('/').slice(-3).join('/');
  if(l.kind==='raster'){l.img=new Image();l.img.src=l.image;await l.img.decode();}
  else{l.features=features(l.data);l.showLabels=l.features.length<=200;if(!l.features.length)throw new Error('Vetor sem geometrias.');l.bounds=boundsOf(l.features);}
  layers.push(l);list();updateRasters();fit();
 }
 function updateRasters(){const select=$('#edit-raster'),old=select.value;select.replaceChildren(new Option('Selecione o DSM base',''));layers.filter(l=>l.kind==='raster').forEach(l=>select.add(new Option(l.name,l.uid)));if(old&&[...select.options].some(o=>o.value===old))select.value=old;else if(select.options.length>1)select.selectedIndex=1;}
 function rasterRef(){const raster=layers.find(l=>l.uid===$('#edit-raster').value);if(!raster)throw new Error('Adicione e selecione o DSM base para a edição.');return {...clone(raster.ref),expected_sources:clone(raster.sources||{})};}
 function payload(){return {raster:rasterRef(),features:clone(edit.features),gap_m:Number($('#edit-gap').value),cell_m:Number($('#edit-cell').value),level_mode:$('#edit-level-mode').value,parents:clone(edit.parents)};}
 function selected(){return edit.features.find(f=>f.id===edit.selected);}
 function remember(before=edit.features){edit.undo.push(clone(before));if(edit.undo.length>30)edit.undo.shift();}
 function syncDraft(){
  if(!edit.features.length){if(draftLayer){const i=layers.indexOf(draftLayer);if(i>=0)layers.splice(i,1);}draftLayer=null;}
  else{if(!draftLayer){draftLayer={kind:'vector',name:'Nova composição · PRELIMINAR',visible:true,opacity:1,color:'#39e5b6',isDraft:true,uid:crypto.randomUUID()};layers.push(draftLayer);}draftLayer.features=edit.features;draftLayer.bounds=boundsOf(edit.features);}
  list();draw();renderEditor();
 }
 function renderEditor(){
  const box=$('#edit-features');box.replaceChildren();
  edit.features.forEach(f=>{const button=document.createElement('button');button.className='edit-feature'+(f.id===edit.selected?' selected':'');button.dataset.editFeature=f.id;const m=edit.metrics?.features.find(r=>r.id===f.id);button.textContent=`${f.id} · ${f.properties.source_name||'Novo polígono'} · ${m?`${fmt(m.area_m2)} m² · cota ${m.level_m===null?'—':fmt(m.level_m,3)} m · ${m.issues.length?m.issues.map(v=>issueNames[v]||v).join(', '):m.warnings?.length?m.warnings.map(v=>issueNames[v]||v).join(', '):'Sem conflito geométrico'}`:'Alterado / aguardando cálculo'}`;button.onclick=()=>selectFeature(f.id);box.append(button);});
  $('#edit-undo').disabled=!edit.undo.length||edit.busy;
  for(const id of ['#edit-apply','#edit-duplicate','#edit-remove'])$(id).disabled=!selected()||edit.busy;
 }
 function selectFeature(id){edit.selected=id;const m=edit.metrics?.features.find(r=>r.id===id);if(m){$('#edit-width').value=m.width_m.toFixed(3);$('#edit-height').value=m.height_m.toFixed(3);$('#edit-angle').value=m.angle_deg.toFixed(3);}$('#edit-level').value=selected()?.properties.editor_requested_level_m??'';renderEditor();draw();}
 function dirty(){
  edit.serial++;edit.metrics=null;clearTimeout(edit.timer);$('#edit-download').replaceChildren();
  edit.features.forEach(f=>{f.properties.editor_state='ALTERADO';delete f.properties.editor_level_m;delete f.properties.editor_cut_m3;delete f.properties.editor_fill_m3;});
  $('#edit-status').textContent=edit.features.length?'Rascunho alterado; recalculando…':'Nenhum polígono no rascunho.';
  $('#edit-summary').textContent='Resultados anteriores invalidados pelas alterações.';syncDraft();
  if(edit.features.length)edit.timer=setTimeout(evaluateDraft,250);
 }
 async function evaluateDraft(){
  const serial=edit.serial;if(!edit.features.length)return;
  try{const result=await api('/api/editor/evaluate',{method:'POST',body:JSON.stringify(payload())});if(serial!==edit.serial)return;edit.metrics=result;
   result.features.forEach(r=>{const f=edit.features.find(f=>f.id===r.id);f.properties.editor_state=r.state;f.properties.editor_level_m=r.level_m;f.properties.editor_cut_m3=r.cut_m3;f.properties.editor_fill_m3=r.fill_m3;});
   $('#edit-status').textContent=result.valid_geometry?(result.features.some(r=>r.warnings?.length)?'Rascunho recalculado com ressalvas de arredondamento do CSV. Confira os corredores no campo.':'Rascunho preliminar recalculado. Nenhum conflito geométrico detectado.'):'Rascunho com conflitos. Confira os polígonos; totais de corte/aterro indisponíveis.';
   $('#edit-summary').textContent=`Área geométrica: ${fmt(result.totals.area_m2)} m²\nCorte estimado: ${result.totals.cut_m3===null?'—':fmt(result.totals.cut_m3)+' m³'}\nAterro estimado: ${result.totals.fill_m3===null?'—':fmt(result.totals.fill_m3)+' m³'}\nResolução: ${fmt(result.cell_m,2)} m · ${result.crs}\n${result.warning}`;
   renderEditor();draw();if(selected()&&!document.activeElement?.id.startsWith('edit-'))selectFeature(edit.selected);
  }catch(e){if(serial===edit.serial)$('#edit-status').textContent=e.message;}
 }
 function addToDraft(layer){
  try{const fs=layer.features.filter(f=>f.geometry?.type==='Polygon');if(!fs.length)throw new Error('Esta camada não contém polígonos simples para editar.');if(edit.features.length+fs.length>200)throw new Error('O rascunho aceita até 200 polígonos.');remember();
   fs.forEach(f=>edit.features.push({type:'Feature',id:'D'+String(++edit.counter).padStart(3,'0'),geometry:clone(f.geometry),properties:{source_name:`${layer.name} · ${f.properties?.quadro||f.id||''}`,source_properties:clone(f.properties||{})}}));
   if(layer.ref&&!edit.parents.some(p=>p.path===layer.ref.path&&p.job===layer.ref.job&&p.file===layer.ref.file&&p.csv_format===layer.ref.csv_format))edit.parents.push({...clone(layer.ref),expected_sources:clone(layer.sources||{})});
   edit.selected=edit.features.at(-1).id;$('#gis-editor').open=true;$('#edit-mode').value='edit';dirty();
  }catch(e){$('#gis-status').textContent=e.message;}
 }
 async function changeFeature(original,options,before=edit.features){
  if(edit.busy)return;edit.busy=true;const serial=++edit.serial;
  try{const transformed=await api('/api/editor/transform',{method:'POST',body:JSON.stringify({raster:rasterRef(),feature:original,options})});if(serial!==edit.serial)return;remember(before);const i=edit.features.findIndex(f=>f.id===original.id);if(i<0)return;edit.features[i]=transformed;dirty();}
  catch(e){edit.features=clone(before);syncDraft();$('#edit-status').textContent=e.message;}
  finally{edit.busy=false;renderEditor();}
 }
 $('#gis-upload-vector').onclick=()=>$('#gis-vector-file').click();
 $('#gis-vector-file').onchange=async e=>{const file=e.target.files[0];if(!file)return;try{if(file.size>128*1024*1024)throw new Error('Limite de vetor: 128 MiB.');const data=new FormData();data.append('vector',file);data.append('crs',$('#gis-vector-crs').value.trim());data.append('csv_format',$('#gis-csv-format').value.trim());$('#gis-status').textContent='Abrindo vetor…';const l=await api('/api/viewer/upload-vector',{method:'POST',body:data});await addLayer(l,l.ref);$('#gis-status').textContent='Vetor posicionado. Use Editar cópia para compor um rascunho.';}catch(err){$('#gis-status').textContent=err.message;}finally{e.target.value='';}};
 $('#edit-new').onclick=async()=>{if(edit.busy)return;try{if(!extent)throw new Error('Adicione um raster ao mapa.');if(edit.features.length>=200)throw new Error('Limite de 200 polígonos.');const preset=$('#edit-preset').value,dims=preset==='custom'?[Number($('#edit-width').value),Number($('#edit-height').value)]:preset.split('x').map(Number);const f=await api('/api/editor/rectangle',{method:'POST',body:JSON.stringify({raster:rasterRef(),center_map:world(canvas.width/2,canvas.height/2),width_m:dims[0],height_m:dims[1],angle_deg:Number($('#edit-angle').value)})});remember();f.id='D'+String(++edit.counter).padStart(3,'0');f.properties={source_name:'Novo retângulo'};edit.features.push(f);edit.selected=f.id;$('#edit-mode').value='edit';dirty();}catch(e){$('#edit-status').textContent=e.message;}};
 $('#edit-apply').onclick=()=>{const f=selected();if(!f||edit.busy)return;if($('#edit-level-mode').value==='specified'&&!$('#edit-level').value.trim()){$('#edit-status').textContent='Informe a cota manual do quadro selecionado.';return;}const original=clone(f);if($('#edit-level-mode').value==='specified')original.properties.editor_requested_level_m=Number($('#edit-level').value);changeFeature(original,{width_m:Number($('#edit-width').value),height_m:Number($('#edit-height').value),angle_deg:Number($('#edit-angle').value),east_m:Number($('#edit-east').value),north_m:Number($('#edit-north').value)});$('#edit-east').value=0;$('#edit-north').value=0;};
 $('#edit-duplicate').onclick=()=>{const f=selected();if(edit.busy||!f||edit.features.length>=200)return;remember();const copy=clone(f);copy.id='D'+String(++edit.counter).padStart(3,'0');edit.features.push(copy);edit.selected=copy.id;dirty();};
 $('#edit-remove').onclick=()=>{if(!selected()||edit.busy)return;remember();edit.features=edit.features.filter(f=>f.id!==edit.selected);edit.selected=edit.features[0]?.id||null;dirty();};
 $('#edit-undo').onclick=()=>{if(edit.busy||!edit.undo.length)return;edit.features=edit.undo.pop();edit.selected=edit.features[0]?.id||null;dirty();};
 for(const id of ['#edit-gap','#edit-cell','#edit-raster'])$(id).onchange=dirty;
 $('#edit-level-mode').onchange=()=>{$('#edit-level').disabled=$('#edit-level-mode').value!=='specified';dirty();};
 $('#edit-save').onclick=async()=>{if(edit.busy)return;try{if(!edit.features.length)throw new Error('O rascunho está vazio.');const serial=edit.serial;edit.busy=true;$('#edit-status').textContent='Salvando nova versão preliminar…';const saved=await api('/api/editor/save',{method:'POST',body:JSON.stringify(payload())});if(serial!==edit.serial)return;const link=document.createElement('a');link.className='button outline';link.href=saved.url;link.textContent='Baixar nova versão · PRELIMINAR';$('#edit-download').replaceChildren(link);$('#edit-status').textContent=`Nova versão ${saved.id.slice(0,8)} salva. Originais preservados; liberação GNSS não transferida.`;sources();}catch(e){$('#edit-status').textContent=e.message;}finally{edit.busy=false;renderEditor();}};
 const navigateDown=canvas.onpointerdown,navigateMove=canvas.onpointermove,navigateUp=canvas.onpointerup,navigateCancel=canvas.onpointercancel;
 canvas.onpointerdown=e=>{
  if($('#edit-mode').value==='edit'&&draftLayer?.visible&&!edit.busy){const pixel=position(e);let hit=null;for(const f of [...edit.features].reverse()){geometry(f.geometry);if(ctx.isPointInPath(...pixel,'evenodd')){hit=f;break;}}draw();if(hit){selectFeature(hit.id);canvas.setPointerCapture(e.pointerId);edit.serial++;clearTimeout(edit.timer);editDrag={feature:clone(hit),before:clone(edit.features),start:world(...pixel),pixel,moved:false};return;}}
  navigateDown(e);
 };
 canvas.onpointermove=e=>{if(!editDrag){navigateMove(e);return;}const pixel=position(e);if(Math.hypot(pixel[0]-editDrag.pixel[0],pixel[1]-editDrag.pixel[1])>4)editDrag.moved=true;if(!editDrag.moved)return;const p=world(...pixel),dx=p[0]-editDrag.start[0],dy=p[1]-editDrag.start[1];const f=selected();if(!f)return;f.geometry=clone(editDrag.feature.geometry);f.geometry.coordinates=f.geometry.coordinates.map(ring=>ring.map(ll=>{const p=project(ll);return unproject([p[0]+dx,p[1]+dy]);}));draw();};
 canvas.onpointerup=e=>{if(!editDrag){navigateUp(e);return;}const move=editDrag;editDrag=null;if(!move.moved)return;const p=world(...position(e));changeFeature(move.feature,{delta_map:[p[0]-move.start[0],p[1]-move.start[1]]},move.before);};
 canvas.onpointercancel=e=>{if(editDrag){edit.features=editDrag.before;editDrag=null;syncDraft();return;}navigateCancel(e);};
 window.addEventListener('hashchange',()=>{if(location.hash==='#visualizador')sources();});sources();
})();
