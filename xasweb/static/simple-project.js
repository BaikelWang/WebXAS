'use strict';

function transferNotice(message) {
  $('transfer-notice').textContent=message;
  $('transfer-notice').hidden=!message;
}

function projectRoles(project,query) {
  let draft;
  try { draft=JSON.parse(sessionStorage.getItem('webxas-draft:'+project.id) || 'null'); } catch {}
  const recent=project.metadata.automation_runs?.at(-1)?.intent || project.metadata.demo_starter?.recipe?.intent;
  const saved=draft?.intent || recent;
  const refs=new Set(query.has('reference')?query.getAll('reference'):saved?.reference_ids || []);
  const excluded=new Set([...refs,...(draft?.standards || []),...(draft?.references || []),
    ...(saved?.reference_ids || []),saved?.conditions?.reference_calibration?.reference_dataset_id]);
  for(const d of project.datasets) {
    const role=d.metadata.import_role;
    if(d.metadata.quick_input_role==='reference' || ['reference','reference_spectrum','standard','calibration_standard'].includes(role) || /^#\s*Data\.role:\s*(reference|standard)\b/im.test(d.raw_text))excluded.add(d.id);
    if(d.reference_dataset_id)excluded.add(d.reference_dataset_id);
  }
  const samples=query.has('sample')?query.getAll('sample'):project.datasets.filter(d=>d.kind!=='support').map(d=>d.id);
  return {samples:[...new Set(samples)].filter(id=>!excluded.has(id)),refs,excludedSamples:samples.filter(id=>excluded.has(id))};
}

function projectInput(d) {
  const m=d.metadata, map=d.mapping;
  if(!d.raw_text?.trim())throw Error('缺少原始光谱文本');
  if(d.raw_text.length>2000000)throw Error('原始光谱超过快速初筛的 200 万字符限制');
  if(!['mu','chi'].includes(d.kind))throw Error('输入类型不适用于快速初筛');
  if(['normalized','difference','background','chi_fit_table','r_space','q_space'].includes(m.import_processing_state) ||
     ['fit','residual','derived_fit'].includes(m.import_role))throw Error('该谱为已处理结果，无法作为初筛输入');
  const blockers=(m.import_analysis_blockers || []).filter(b=>!(b==='chi_weighting_requires_verification' && d.kind==='chi' && m.input_kweight_confirmed===true));
  if(blockers.length)throw Error('原始输入待核查（'+blockers.join('、')+'）');
  if(!map || m.mapping_confirmed!==true)throw Error('请在工作台「编辑数据条件」确认列定义和单位');
  if(d.kind==='mu')return {kind:'mu',mapping:{...map}};
  if(m.input_kweight_confirmed!==true || !Number.isInteger(m.input_kweight) || m.input_kweight<0 || m.input_kweight>3)throw Error('请在工作台声明并确认 χ(k) 的输入 k 权重');
  return {kind:'chi',declaration:{k_column:map.energy,chi_column:map.signal,unit:'inverse_angstrom',input_weight:m.input_kweight}};
}

async function openQuickProject(pid,query) {
  state.sourceProject=pid;
  $('upload-panel').hidden=true;
  $('return-project').href='/auto?'+new URLSearchParams({project:pid});
  $('return-project').hidden=false;
  for(const link of document.querySelectorAll('.platform-header a[href="/auto?view=home"]'))link.href='/auto?'+new URLSearchParams({view:'home',resume:pid});
  $('status').textContent='正在读取工程光谱…';
  controls();
  const project=await api('/api/pro/projects/'+encodeURIComponent(pid));
  if(project.id!==pid)throw Error('返回的工程身份与当前链接不一致。');
  $('project-source').textContent=project.title;
  $('project-source').hidden=false;
  const {samples,refs,excludedSamples}=projectRoles(project,query), messages=[];
  const byId=new Map(project.datasets.map(d=>[d.id,d]));
  for(const id of new Set(excludedSamples))messages.push((byId.get(id)?.filename || id)+' · 参考谱或校准标准，已从样品中排除');
  for(const id of refs) {
    const d=byId.get(id);
    if(d?.raw_text?.trim() && d.raw_text.length<=2000000)state.supports.push({name:d.filename,role:'reference_spectrum',text:d.raw_text});
    else messages.push((d?.filename || id)+' · 参考谱原始文本不可用');
  }
  if(state.supports.length>30 || state.supports.reduce((n,s)=>n+s.text.length,0)>8000000){
    throw Error('所选参考谱超过初筛接口的 30 份或 800 万字符上限，请返回工程缩小参考范围。');
  }
  for(const id of samples) {
    const d=byId.get(id);
    try {
      if(!d)throw Error('工程中找不到指定样品');
      const input=projectInput(d);
      const rows=d.raw_text.split(/\r?\n/).map(line=>line.trim()).filter(line=>/^[+\-.\d]/.test(line));
      const context={};
      if(d.element)context.element=d.element;
      if(d.edge)context.edge=d.edge;
      if(d.sample_id)context.sample=d.sample_id;
      state.datasets.push({id:d.id,filename:d.filename,label:d.metadata.display_name || d.filename,
        rows:rows.length,columns:rows[0]?.split(/[\s,]+/).length || 0,raw_text:d.raw_text,purpose:'spectrum',context,
        projectInput:input,projectSelection:{kind:d.kind,...d.mapping},
        projectEvidence:{project_id:pid,dataset_id:d.id,raw_sha256:d.raw_file.sha256}});
    } catch(e) {messages.push((d?.filename || id)+' · '+e.message);}
  }
  transferNotice(messages.join('；'));
  renderFiles();render();controls();
  if(state.datasets.length)await runAll();
  else $('status').textContent='当前工程没有可初筛的已选样品。请返回当前工程核对样品用途和输入定义。';
}

function handoffMetadata(d,target) {
  const updated=structuredClone(target);
  const selection=d.result?.input_identification?.selection || d.input_identification?.selection;
  const context={...(d.result?.context || {}),...d.context};
  if(context.element)updated.element=context.element;
  if(context.edge)updated.edge=context.edge;
  if(context.sample)updated.sample_id=context.sample;
  updated.metadata.quick_input_role=d.purpose;
  if(!selection)return updated;
  if(selection.kind==='chi'){
    updated.kind='chi';
    updated.mapping.energy=selection.energy;updated.mapping.signal=selection.signal;
    updated.metadata.input_kweight=selection.input_weight;
  } else if(selection.kind==='mu'){
    updated.kind='mu';
    for(const key of ['energy','signal','reference','energy_unit','mode'])if(selection[key]!=null)updated.mapping[key]=selection[key];
  }
  // Automatic screening choices remain available for review in the workbench.
  updated.metadata.quick_input_selection=selection;
  return updated;
}

async function continueInWorkbench() {
  if(state.transferring || state.sourceProject || !state.datasets.some(d=>d.purpose==='spectrum'))return;
  state.transferring=true;controls();error();transferNotice('正在准备工程光谱…');
  try {
    const scope=JSON.stringify(state.datasets.map(d=>[d.id,d.purpose]));
    if(state.handoff?.scope===scope){
      location.assign('/auto?'+new URLSearchParams({project:state.handoff.id}));
      return;
    }
    if(!state.handoff){
      const created=await post('/api/pro/projects',{title:'快速初筛光谱'});
      state.handoff={id:created.id,files:new Map(),synced:new Set()};
    }
    const handoff=state.handoff, path='/api/pro/projects/'+encodeURIComponent(handoff.id);
    let project=await api(path);
    const samples=[],refs=[];
    for(const file of new Set(state.datasets.map(d=>d.file))){
      const originals=state.datasets.filter(d=>d.file===file);
      if(!handoff.files.has(file)){
        const before=new Set(project.datasets.map(d=>d.id));
        const form=new FormData();form.append('file',file);
        project=await api(path+'/datasets?expected_revision='+project.revision,{method:'POST',body:form});
        handoff.files.set(file,project.datasets.filter(d=>!before.has(d.id)).map(d=>d.id));
      }
      const ids=handoff.files.get(file).slice();
      for(const d of originals){
        const n=ids.findIndex(id=>project.datasets.some(item=>item.id===id && item.filename===d.filename && item.raw_text===d.raw_text));
        if(n<0)throw Error(d.filename+' 的原始数据身份未能匹配，已保留工程和输入。');
        const id=ids.splice(n,1)[0], target=project.datasets.find(item=>item.id===id);
        if(!handoff.synced.has(id)){
          const dataset=handoffMetadata(d,target);
          if(JSON.stringify(dataset)!==JSON.stringify(target)){
            project=await api(path+'/datasets/'+encodeURIComponent(id),{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_revision:project.revision,dataset})});
          }
          handoff.synced.add(id);
        }
        (d.purpose==='spectrum'?samples:refs).push(id);
      }
    }
    const intent={task:'process',dataset_ids:samples,reference_ids:[],requested_operations:[],conditions:{}};
    sessionStorage.setItem('webxas-draft:'+project.id,JSON.stringify({revision:project.revision,view:'config',dirty:true,intent,references:refs,standards:[]}));
    handoff.scope=scope;
    location.assign('/auto?'+new URLSearchParams({project:project.id,mode:'process'}));
  } catch(e){transferNotice('');error('进入工作台失败：'+e.message);}
  finally{state.transferring=false;controls();}
}

$('continue-project').addEventListener('click',continueInWorkbench);
const quickQuery=new URLSearchParams(location.search);
if(quickQuery.get('project'))openQuickProject(quickQuery.get('project'),quickQuery).catch(e=>{
  error(e.message);$('status').textContent='读取工程光谱失败。';controls();
});
