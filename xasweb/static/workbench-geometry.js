'use strict';

let geometryState = {project:null, pairs:{}};

function restoreGeometryPairs(pairs) {
  geometryState={project:S.project?.id, pairs:structuredClone(pairs||{})};
}

function currentGeometryPairs() {
  if(geometryState.project!==S.project?.id) restoreGeometryPairs({});
  return geometryState.pairs;
}

function selectedGeometryPairs(){
  const pairs=currentGeometryPairs();
  return Object.fromEntries(Object.entries(pairs).filter(([id])=>S.selected.has(id)));
}

function renderGeometryControls(){
  const box=$('geometry-panel');
  const spectra=(S.project?.datasets||[]).filter(d=>d.kind==='mu');
  const samples=spectra.filter(d=>S.selected.has(d.id));
  box.hidden=$('task').value==='plot' || !samples.length;
  if(box.hidden)return;
  const sample=$('geometry-sample'), ref=$('geometry-reference'), old=sample.value;
  const fill=(el,items)=>items.map(d=>new Option(d.filename,d.id));
  sample.replaceChildren(...fill(sample,samples));
  if(samples.some(d=>d.id===old))sample.value=old;
  $('geometry-sample-row').hidden=samples.length===1;
  const pair=currentGeometryPairs()[sample.value];
  const choices=spectra.filter(d=>d.id!==sample.value && (!d.metadata?.mapping_source_dataset_id||d.id===pair?.reference_dataset_id));
  ref.replaceChildren(new Option('不使用对照',''),...fill(ref,choices));
  ref.value=pair?.reference_dataset_id||'';
  $('geometry-declaration').hidden=!ref.value;
  $('geometry-relation').value=pair?.relationship||'';
  $('geometry-note').value=pair?.note||'';
}

function readGeometryEditor(){
  const sid=$('geometry-sample').value, rid=$('geometry-reference').value;
  const pairs=currentGeometryPairs();
  if(!sid)return;
  if(!rid){delete pairs[sid];return;}
  pairs[sid]={reference_dataset_id:rid,relationship:$('geometry-relation').value,note:$('geometry-note').value.trim()};
}

function bindGeometryControls() {
  $('geometry-sample').onchange=renderGeometryControls;
  $('geometry-metadata').onclick=()=>{
    const id=$('geometry-reference').value;
    if(!id)return;
    $('edit-dataset').value=id;
    renderMetadata();openDialog('metadata-dialog');
  };
  $('geometry-reference').onchange=action(async()=>{
    const old=currentGeometryPairs()[$('geometry-sample').value];
    if(old?.reference_dataset_id!==$('geometry-reference').value){
      $('geometry-relation').value='';$('geometry-note').value='';
    }
    readGeometryEditor();renderGeometryControls();S.plan=null;S.dirty=true;await preflight();
  });
  for(const id of ['geometry-note','geometry-relation']){
    $(id).onchange=action(async()=>{readGeometryEditor();S.plan=null;S.dirty=true;await preflight();});
  }
  $('geometry-upload').onclick=()=>$('geometry-file').click();
  $('geometry-file').onchange=action(async()=>{
    const field=$('geometry-file'),file=field.files[0],sid=$('geometry-sample').value;field.value='';
    if(!file||!sid)return;
    const before=new Set(S.project.datasets.map(d=>d.id));
    await upload([file],'geometry');
    const added=S.project.datasets.filter(d=>!before.has(d.id)&&d.kind==='mu');
    if(added.length!==1){status('请选择导入的对照谱。');return;}
    currentGeometryPairs()[sid]={reference_dataset_id:added[0].id,relationship:'',note:''};
    renderGeometryControls();S.plan=null;S.dirty=true;await preflight();$('geometry-relation').focus();
  });
}

function geometryEvidence(g, name) {
  const status={divergent:'检测到持续偏离',no_sustained_divergence:'比较区间内未见持续偏离',inconclusive:'比较条件不足'};
  const title='<strong>'+esc(status[g.status]||'几何对照')+'</strong> · '+esc(name(g.reference_dataset_id));
  const rows=(g.profile_rows||[]).filter(r=>Array.isArray(r)&&r.length===4&&r.every(Number.isFinite));
  const window=qualityPair(g.window_eV);
  const details=(g.status==='inconclusive' && g.summary ? '<p>'+esc(g.summary)+'</p>' : '')+'<details><summary>配对依据</summary><p>'+esc(g.note||'')+'</p></details>';
  if(rows.length<2)return '<p>'+title+'</p>'+details;
  const lo=rows[0][0], hi=rows.at(-1)[0];
  if(!(hi>lo))return '<p>'+title+'</p>'+details;
  const values=rows.flatMap(r=>r.slice(1,3));
  const low=Math.min(...values), high=Math.max(...values);
  const x=v=>40+312*(v-lo)/(hi-lo), y=v=>88-67*(v-low)/(high-low||1);
  const points=i=>rows.map(r=>x(r[0]).toFixed(1)+','+y(r[i]).toFixed(1)).join(' ');
  const marker=g.status==='divergent' && Number.isFinite(g.cutoff_eV) && g.cutoff_eV>=lo && g.cutoff_eV<=hi
    ? '<path d="M'+x(g.cutoff_eV)+' 13V89" stroke="#995922" stroke-dasharray="2 3"/>' : '';
  return '<figure class="quality-curve geometry-curve"><figcaption>'+title+'</figcaption><svg viewBox="0 0 380 118" role="img" aria-label="样品实线与几何对照虚线，按实际记录能量比较">'+
    '<path d="M40 15V89H352" stroke="#8e9591" fill="none"/>'+marker+
    '<polyline points="'+points(1)+'" fill="none" stroke="#07655b" stroke-width="2"/><polyline points="'+points(2)+'" fill="none" stroke="#995922" stroke-width="1.7" stroke-dasharray="5 3"/>'+
    '<text x="37" y="25" text-anchor="end">'+esc(compactNumber(high))+'</text><text x="37" y="89" text-anchor="end">'+esc(compactNumber(low))+'</text>'+
    '<text x="40" y="106">'+esc(compactNumber(lo))+'</text><text x="352" y="106" text-anchor="end">'+esc(compactNumber(hi))+' eV</text></svg>'+
    '<figcaption>实线为样品，虚线为对照。纵轴以吸收边阶归一。'+(window?' 比较范围 '+esc(energyLabel(window))+'。':'')+'</figcaption></figure>'+details;
}

function openGeometryControls(id){
  $('feature-options').open=true;
  $('geometry-panel').open=true;
  if(id && [...$('geometry-sample').options].some(o=>o.value===id))$('geometry-sample').value=id;
  renderGeometryControls();
  ($('geometry-reference').value ? $('geometry-relation') : $('geometry-reference')).focus();
}
