'use strict';

const qualityGoals = {
  process:'检查光谱质量', xanes:'判断近边与组分', exafs:'拟合局域结构', series:'比较多谱与状态', plot:'绘制科研图件'
};
const qualityScopes = {near_edge:'近边分析',exafs:'EXAFS 分析',component:'参考组分'};
const qualityStates = {unassessed:'未评估',usable:'可用',limited:'受限',unavailable:'不可用',supported:'支持',not_supported:'不支持',inconclusive:'暂不能判断'};
let reportSample = '', reportRun = '';

function syncTargetReference(restored) {
  const menu=$('target-reference');
  const previous=restored ?? menu.value;
  const refs=(S.project?.datasets || []).filter(d=>S.references.has(d.id));
  const active=['xanes','series'].includes($('task').value) && (S.operations||[]).includes('lcf');
  menu.replaceChildren(new Option('查看整体模型适用性',''));
  for(const ref of refs)menu.add(new Option(ref.filename,ref.id));
  menu.value=active && refs.some(d=>d.id===previous) ? previous : '';
  $('target-reference-row').hidden=!active || refs.length===0;
}

function runHistoryLabel(run,index) {
  const ids=run.intent?.dataset_ids || [];
  const d=S.project?.datasets.find(d=>d.id===ids[0]);
  const sample=(d?.filename || '工程光谱')+(ids.length>1?' 等 '+ids.length+' 条':'');
  return (index+1)+' · '+sample+' · '+(qualityGoals[run.task]||run.task)+' · '+stateLabel(run.state);
}

function showSavedState(){
  const label=$('saved-indicator');
  const stage=document.body.dataset.stage;
  label.hidden=stage==='empty';
  if(label.hidden)return;
  if(stage==='read'){label.textContent='已保存的分析记录';return;}
  if(stage==='running'){label.textContent='工程已保存';return;}
  let draft;
  try {draft=JSON.parse(sessionStorage.getItem('webxas-draft:'+S.project?.id) || 'null');} catch {}
  label.textContent=draft?.view==='config' && draft.revision===S.project?.revision && S.plan && !advancedPending
    ? '工程已保存 · 本页设置已暂存' : '工程已保存';
}

function recentProjects() {
  try {const list=JSON.parse(localStorage.getItem('webxas-qc-recents') || '[]');return Array.isArray(list)?list:[];}catch{return [];}
}

function updateRecentProjects() {
  if(!S.project?.datasets.length)return;
  const project=S.project;
  const runs=project.metadata.automation_runs || [];
  const entry={id:project.id,title:project.title,samples:project.datasets.map(d=>d.filename),runs:runs.slice(-20).map((run,i)=>({id:run.id,label:runHistoryLabel(run,runs.length-Math.min(20,runs.length)+i)}))};
  try {
    const items=recentProjects().filter(p=>p.id!==entry.id);
    localStorage.setItem('webxas-qc-recents',JSON.stringify([entry,...items].slice(0,15)));
  } catch {}
}

function renderProjectCatalog(){
  const host=$('history-catalog');host.replaceChildren();
  const list=recentProjects();
  if(!list.length)return;
  const h=document.createElement('h3');h.textContent='此浏览器的最近工程';host.append(h);
  for(const p of list){
    const details=document.createElement('details'),summary=document.createElement('summary');
    summary.textContent=p.title+' · '+(p.samples[0]||'工程光谱')+(p.samples.length>1?' 等 '+p.samples.length+' 条':'');
    details.append(summary);
    const rows=p.runs.length?[...p.runs].reverse():[{label:'打开工程设置'}];
    for(const run of rows){const a=document.createElement('a');const query=new URLSearchParams({project:p.id});if(run.id)query.set('run',run.id);
      a.href='/auto?'+query;a.textContent=run.label;details.append(a);}
    host.append(details);
  }
}

function updateQualityWorkspace(stage) {
  if(stage!=='config')placeCurrentQuestion(false);
  $('intake-title').textContent=stage==='empty'?'上传光谱':'当前光谱';
  $('goal-heading').textContent=stage==='empty'?'选择研究目的':'研究目的';
  $('same-mode').hidden=stage!=='read';
  if(stage!=='read')document.body.classList.remove('show-goals');
  $('dataset-details').hidden=stage==='empty';
  const context=$('sample-context');
  context.hidden=stage==='empty';
  if(!context.hidden){
    const chosen=S.project.datasets.filter(d=>S.selected.has(d.id));
    context.textContent=chosen.length?(chosen[0].filename+(chosen.length>1?' 等 '+chosen.length+' 条样品谱':'')):'请选择本次分析的样品谱';
  }
  showSavedState();
  updateRecentProjects();
}

function compactNumber(value) {
  if(typeof value!=='number'||!Number.isFinite(value))return '';
  return String(Number(value.toPrecision(5)));
}

function qualityPair(value) {
  return Array.isArray(value) && value.length===2 && value.every(Number.isFinite) && value[1]>=value[0] ? value:null;
}

function qualityBand(evidence) {
  return qualityPair(evidence?.affected_eV);
}

function energyLabel(range) {
  return range.map(x=>String(Number(x.toFixed(2)))).join('–')+' eV';
}

function qualityBadge(row) {
  let label=qualityStates[row.status]||row.status;
  if(row.scope==='component' && row.evidence?.structure_support && row.status==='supported')label='相对支持';
  return '<span class="quality-badge state-'+esc(row.status)+'">'+esc(label)+'</span>';
}

function placeCurrentQuestion(blocked) {
  const slot=$('condition-slot'), question=$('questions');
  if(blocked && document.body.dataset.stage==='config') {
    slot.append(question);slot.hidden=false;
  } else {
    $('plan-summary').before(question);slot.hidden=true;
  }
}

function renderPreflightQuality(plan) {
  if(!plan)placeCurrentQuestion(false);
  const host=$('preflight-quality');
  host.hidden=true;host.replaceChildren();
  if(!plan || plan.questions?.some(q=>q.blocking))return;
  const pending=(plan.questions||[]).filter(q=>['single_edge_unresolved','normalization_unresolved','detector_repeat_unstable'].includes(q.code) && !q.blocking);
  if(pending.length){
    const title=document.createElement('strong');title.textContent='以下光谱暂缓，其余样品可继续处理';host.append(title);
    for(const q of pending){
      const button=document.createElement('button');button.type='button';button.className='text-button';
      const step=q.code==='normalization_unresolved';
      if(q.code==='detector_repeat_unstable'){
        host.append(document.createElement('br'),detectorButton(q.dataset_id));continue;
      }
      button.textContent=(S.project.datasets.find(d=>d.id===q.dataset_id)?.filename||'样品')+(step?' · 归一化检查':' · 查看边位检查');
      button.onclick=()=>step?openNormalizationReview(q.dataset_id):openSingleEdgeReview(q.dataset_id);
      host.append(document.createElement('br'),button);
    }
    host.hidden=false;return;
  }
  const rows=plan.quality_assessments||[];
  for(const q of rows.filter(row=>row.scope==='near_edge' && row.evidence?.detector_repeat)){
    const line=document.createElement('p');line.textContent=q.evidence.detector_repeat.summary;
    host.append(line,detectorButton(q.dataset_id));host.hidden=false;
  }
  const localSteps=rows.filter(q=>q.scope==='near_edge' && ['local_only','descriptive_only'].includes(q.evidence?.normalization_check?.status));
  for(const q of localSteps){
    const line=document.createElement('p');
    const name=S.project?.datasets.find(d=>d.id===q.dataset_id)?.filename||'当前谱';
    line.textContent=name+(q.evidence.normalization_check.status==='descriptive_only'?' · 可查看原信号，归一化幅度待核对':' · 已采用局部近边归一化');host.append(line,normalizationButton(q.dataset_id));
    host.hidden=false;
  }
  const unassigned=rows.find(q=>q.scope==='near_edge' && q.evidence?.edge_assignment==='unassigned' &&
    q.evidence?.single_edge_check?.status==='supported');
  if(unassigned){
    const note=document.createElement('p');note.textContent=unassigned.summary;
    const edit=document.createElement('button');edit.type='button';edit.className='text-button';
    edit.textContent='确认测量元素与吸收边';
    edit.onclick=()=>{$('edit-dataset').value=unassigned.dataset_id;renderMetadata();openDialog('metadata-dialog');};
    host.append(note,edit);host.hidden=false;
  }
  const warnings=rows.filter(r=>r!==unassigned && !r.evidence?.normalization_check && ['limited','unavailable'].includes(r.status));
  if(!warnings.length)return;
  const first=warnings[0], name=S.project?.datasets.find(d=>d.id===first.dataset_id)?.filename;
  host.insertAdjacentHTML('beforeend','<strong>'+esc(name||'当前光谱')+' · '+esc(qualityScopes[first.scope]||'质量检查')+'</strong><p>'+esc(first.summary)+'</p>'+
    (qualityBand(first.evidence)?'<small>受影响范围 '+esc(energyLabel(qualityBand(first.evidence)))+'</small>':'')+
    (first.action?'<p>'+esc(first.action)+'</p>':''));
  host.hidden=false;
}

function spectrumEvidence(evidence){
  const zone=qualityBand(evidence);
  const trace=(Array.isArray(evidence.overview)?evidence.overview:[]).filter(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite));
  if(trace.length<2)return zone?'<p>受影响能区 <b>'+esc(energyLabel(zone))+'</b></p>':'';
  const allX=trace.map(p=>p[0]), allY=trace.map(p=>p[1]);
  const lo=Math.min(...allX),hi=Math.max(...allX),low=Math.min(...allY),high=Math.max(...allY);
  if(!(hi>lo))return '';
  const x=v=>26+354*(v-lo)/(hi-lo),y=v=>87-70*(v-low)/(high-low||1);
  const points=trace.map(([a,b])=>x(a).toFixed(1)+','+y(b).toFixed(1)).join(' ');
  let band='';
  if(zone && zone[1]>=lo && zone[0]<=hi){
    const from=x(Math.max(lo,zone[0])),to=x(Math.min(hi,zone[1]));
    band='<rect x="'+from+'" y="10" width="'+Math.max(.7,to-from)+'" height="78" fill="#f5c079"/><path d="M'+from+' 10V88 M'+to+' 10V88" stroke="#ad5c13" stroke-dasharray="3 2"/>';
  }
  return '<figure class="quality-curve"><svg viewBox="0 0 410 114" role="img" aria-label="实测光谱与质量检查能区">'+band+
    '<path d="M26 12V88H380" stroke="#91a8a3" fill="none"/><polyline points="'+points+'" stroke="#116760" stroke-width="1.7" fill="none" stroke-linejoin="round"/>'+
    '<text x="26" y="105">'+esc(compactNumber(lo))+'</text><text x="380" y="105" text-anchor="end">'+esc(compactNumber(hi))+' eV</text></svg><figcaption>'+
    (zone?'<i></i> 受影响能区 '+esc(energyLabel(zone)):'实测光谱 · 能量 / eV')+'</figcaption></figure>';
}

function componentEvidence(e, sampleId, name) {
  const rows=[['保留目标组分',e.rms_full],['移除目标组分',e.rms_without_target]].filter(([,v])=>typeof v==='number'&&Number.isFinite(v));
  let html='';
  if(rows.length){const max=Math.max(...rows.map(r=>r[1]),1e-15);
    html='<div class="rms-comparison"><span>拟合 RMS 误差 · 归一化吸收</span>'+rows.map(([label,v])=>
      '<div><span>'+label+'</span><i><b style="width:'+Math.min(100,100*v/max)+'%"></b></i><strong>'+esc(compactNumber(v))+'</strong></div>').join('')+'</div>';}
  html+=landmarkTable(e,sampleId,name);
  if(e.quantification==='not_established')html='<p><strong>含量</strong>　缺少定量标定</p>'+html;
  if(Number.isFinite(e.coefficient)){
    const value='目标组分拟合系数 '+esc(compactNumber(e.coefficient));
    html+=e.quantification==='not_established'?'<details><summary>查看模型系数</summary><p>'+value+'，仅对应本组参考谱。</p></details>':'<p class="target-coeff">'+value+'</p>';
  }
  if(Number.isFinite(e.rms_gain) && Number.isFinite(e.min_absolute_rms_gain))
    html+='<details class="qc-threshold"><summary>核对判据</summary><p>移除目标后 RMS 增量 '+esc(compactNumber(e.rms_gain))+'，预设最低增量 '+esc(compactNumber(e.min_absolute_rms_gain))+'。</p>'+
      (Number.isFinite(e.min_relative_rms_gain)?'<p>最低相对增量 '+esc(compactNumber(100*e.min_relative_rms_gain))+'%。</p>':'')+
      (Number.isFinite(e.min_coefficient)?'<p>最低目标系数 '+esc(compactNumber(e.min_coefficient))+'。</p>':'')+'</details>';
  return html;
}

function syncReadingSample(id){
  if(!id || !S.workflow?.quality_assessments?.some(r=>r.dataset_id===id))return;
  reportSample=id;renderQualityReport(S.workflow);
}

function renderQualityReport(run) {
  const host=$('quality-report'), archive=$('archived-download');
  host.replaceChildren();host.hidden=!run;
  archive.hidden=!run || !S.delivery;
  if(!archive.hidden)archive.href=auto('/deliveries/'+encodeURIComponent(S.delivery.id)+'/download');
  if(!run)return;
  const records=run.quality_assessments||[];
  if(!records.length){
    host.innerHTML='<h3>本次记录未保存逐项科研判断</h3><p>可查看本次交付的图件、方法和原始数据。</p>';
    return;
  }
  const ids=[...new Set(records.map(r=>r.dataset_id))];
  if(reportRun!==run.id || !ids.includes(reportSample))reportSample=ids[0];
  reportRun=run.id;
  const selected=records.filter(r=>r.dataset_id===reportSample);
  const title=document.createElement('div');title.className='quality-title';
  const heading=document.createElement('h3');heading.textContent='这条谱能回答什么？';title.append(heading);
  const name=id=>S.project.datasets.find(d=>d.id===id)?.filename||id||'当前样品';
  if(ids.length>1){const menu=document.createElement('select');menu.setAttribute('aria-label','查看样品科研判断');
    for(const id of ids)menu.add(new Option(name(id),id));menu.value=reportSample;
    menu.onchange=()=>{reportSample=menu.value;renderQualityReport(run);const filter=$('sample-filter');if([...filter.options].some(o=>o.value===reportSample)){filter.value=reportSample;renderFigureCards();}};
    title.append(menu);
  } else {const sample=document.createElement('small');sample.textContent=name(reportSample);title.append(sample);}
  host.append(title);
  const grid=document.createElement('div');grid.className='quality-grid';
  const displayed=[...selected];
  for(const scope of ['near_edge','exafs']){
    if(!selected.some(r=>r.scope===scope))displayed.push({scope,status:'unassessed',summary:'本次记录未保存这一能区的质量判断。',action:'可用原始吸收谱检查覆盖范围。'});
  }
  const primary=selected.find(r=>r.scope==='component' && run.intent?.lcf?.target_reference_id) || selected.find(r=>qualityBand(r.evidence)) || selected.find(r=>Array.isArray(r.evidence?.overview));
  for(const row of displayed){
    const article=document.createElement('article');
    const target=row.scope==='component' && row.evidence?.target_reference_id;
    const heading=(qualityScopes[row.scope]||row.scope)+(target?' · '+name(target):'');
    article.innerHTML='<div>'+qualityBadge(row)+'<h4>'+esc(heading)+'</h4></div><p>'+esc(row.summary||'')+'</p>'+
      (row.action?'<small><b>下一步</b> '+esc(row.action)+'</small>':'');
    if(row.scope==='component')article.insertAdjacentHTML('beforeend',componentEvidence(row.evidence||{},row.dataset_id,name)+axisSources(run,row.dataset_id,row.evidence||{}));
    if(row.scope==='near_edge' && row.evidence?.detector_repeat)article.append(detectorButton(row.dataset_id,run));
    if(row.scope==='near_edge' && row.evidence?.normalization_check)article.append(normalizationButton(row.dataset_id,run));
    if(row.scope==='near_edge' && ['paired_edge_conflict','single_edge_unresolved'].includes(row.evidence?.reason)){
      const button=document.createElement('button');
      button.type='button';button.className='quiet';button.textContent='查看原始边位记录';
      button.onclick=()=>row.evidence.reason==='single_edge_unresolved'?openSingleEdgeReview(row.dataset_id,run):openEdgeReview(row.dataset_id,run);
      article.append(button);
    }
    grid.append(article);
  }
  host.append(grid);
  const paired=selected.find(r=>r.evidence?.geometry_comparison?.reference_dataset_id);
  const bandRow=selected.find(r=>qualityBand(r.evidence)) || primary;
  const curve=(paired && geometryEvidence(paired.evidence.geometry_comparison,name)) || (bandRow && spectrumEvidence(bandRow.evidence||{}));
  if(curve){const graph=document.createElement('div');graph.className='qc-graph';graph.innerHTML=curve;host.append(graph);}
  else {
    const order=({process:['F02','F01'],xanes:['F09','F02'],exafs:['F07','F05'],series:['F10','F02'],plot:['F02','F05']})[run.task]||[];
    const list=(S.delivery?.figures||[]).filter(f=>f.filename?.endsWith('.png') && f.dataset_ids?.includes(reportSample));
    const figure=order.map(family=>list.find(f=>f.family===family)).find(Boolean)||list[0];
    if(figure){
      const block=document.createElement('a');block.className='qc-figure-link';block.href='#result-'+encodeURIComponent(figure.id);
      const img=document.createElement('img');img.src=previewURL(figure);img.alt=moduleTitle(figure);
      const caption=document.createElement('span');caption.textContent='查看证据图 · '+moduleTitle(figure)+' →';
      block.append(img,caption);host.append(block);
      block.onclick=()=>{tab('figures');const filter=$('sample-filter');if(filter.value && filter.value!==reportSample){filter.value='';renderFigureCards();}};
    }
  }
}
