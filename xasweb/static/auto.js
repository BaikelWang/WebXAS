'use strict';
const $=id=>document.getElementById(id);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const tasks=Object.fromEntries(MODES.map(([id,name])=>[id,name]));
const S={project:null,workflow:null,delivery:null,selected:new Set(),references:new Set(),standards:new Set(),busy:false,dirty:false,job:null,plan:null,checkToken:0,overrides:{},question:null,figures:[],operations:[],familyChoices:null,focus:new Map()};
const json=body=>({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
async function api(path,opts){const r=await fetch(path,opts);if(!r.ok){let e;try{e=await r.json();}catch{e={message:r.statusText};}const err=Error(e.message||e.detail||JSON.stringify(e));err.code=e.code;err.status=r.status;throw err;}return r.json();}
const pro=tail=>`/api/pro/projects/${S.project.id}${tail}`;
const auto=tail=>`/api/auto/projects/${S.project.id}${tail}`;
let statusTimer;const status=t=>{clearTimeout(statusTimer);$('status').textContent=t;if(t)statusTimer=setTimeout(()=>{if($('status').textContent===t)$('status').textContent='';},3000);};
const stateLabel=s=>({succeeded:'已完成',partial:'部分结果可用',needs_input:'需要补充信息',failed:'计算失败',cancelled:'已取消',interrupted:'任务已中断',timed_out:'计算超时'}[s]||s||'');
function openDialog(id){if($(id).open)return;S.focus.set(id,document.activeElement);$(id).showModal();}
function closeDialog(id){if($(id).close)$(id).close();}
document.querySelectorAll('dialog').forEach(d=>d.addEventListener('close',()=>{const f=S.focus.get(d.id);if(f?.isConnected&&!f.disabled)f.focus();}));
document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>closeDialog(b.dataset.close));
function busy(v){S.busy=v;document.querySelectorAll('button,input,select').forEach(x=>{if(x.closest('#image-dialog')||x.dataset.close)return;x.disabled=v||x.dataset.unavailable==='true';});$('cancel').disabled=!v;$('save-project').disabled=!S.project||v;$('analyze').disabled=v||advancedPending||!S.plan||S.plan.questions.some(q=>q.blocking);$('download').disabled=v||!S.delivery;$('edit-data').disabled=v||!S.project?.datasets.length;}
function action(fn){return async(...args)=>{if(S.busy)return;$('error').hidden=true;busy(true);try{await fn(...args);}catch(e){$('error').textContent=e.message;$('error').hidden=false;status('');}finally{busy(false);}};}
function setDeep(obj,path,value){const keys=path.split('.');if(keys.some(k=>['__proto__','constructor','prototype'].includes(k)))throw Error('无效字段');let cur=obj;keys.slice(0,-1).forEach(k=>{if(!cur[k]||typeof cur[k]!=='object')cur[k]={};cur=cur[k];});cur[keys.at(-1)]=value;}
function merge(a,b){for(const [k,v]of Object.entries(b)){if(['__proto__','constructor','prototype'].includes(k))continue;if(v&&typeof v==='object'&&!Array.isArray(v))a[k]=merge(a[k]&&typeof a[k]==='object'?a[k]:{},v);else a[k]=v;}return a;}
function clearConfirmations(reset=false){['references-confirmed','joint-confirmed','independent-repeats','calibration-confirmed'].forEach(id=>$(id).checked=false);S.overrides=reset?{}:Object.fromEntries(Object.entries(S.overrides).filter(([key])=>['processing_overrides','dataset_overrides','use_existing_processing','calibration_ids','fit','lcf','model_recipe_id'].includes(key)));S.plan=null;}
function invalidate(){clearConfirmations();S.dirty=true;S.checkToken++;renderOutput();}
function setProject(p,selectAll=false){const previous=S.project?.id;S.project=p;if(selectAll||p.id!==previous)S.view=null;if(p.datasets.length)localStorage.setItem('webxas-auto-project',p.id);history.replaceState(null,'',`/auto?project=${encodeURIComponent(p.id)}`);if(previous&&previous!==p.id){S.selected.clear();S.references.clear();S.standards.clear();clearConfirmations(true);S.checkToken++;S.workflow=null;S.delivery=null;inlineIntentBase=null;$('model').value='';$('calibration-reference').value='';$('raw-preview').hidden=true;}
 const exerciseId=p.metadata.demo_exercise;const demoId=exerciseId||p.metadata.demo_template?.id;const starter=p.metadata.demo_starter;const guide=$('demo-guide');guide.hidden=!(demoId||starter);if(demoId||starter){const back=guide.querySelector('a');back.href='/demos?'+((exerciseId||starter?.id==='repeat-merge')?'exercise':'case')+'='+encodeURIComponent(demoId||starter.id);back.textContent='示例步骤与参照值 ↗';}
 if(p.metadata.xas_library){const back=guide.querySelector("a");back.href="/database";back.textContent="查看参考谱来源";guide.hidden=false;}
 $('library-project-source').hidden=!p.metadata.xas_library;
 const context=p.metadata.knowledge_context;
 const note=$('knowledge-config-note');
 note.replaceChildren();note.hidden=true;
 if(context?.case_id==='iron-oxide' && ['paired','mdr'].includes(context.branch)) {
   const article='/knowledge/cases/iron-oxide?branch='+context.branch;
   const link=document.createElement('a');link.href=article+'#rule-applicability';link.textContent='专题的参考谱依据';
   const scope=document.createElement('span');
   scope.textContent=context.branch==='paired'?'案例初始配置 · 同批胶带、已知两相称量对照。':'案例初始配置 · 跨源压力测试，系数仅用于比较。';
   note.append(scope,link);note.hidden=false;
   const back=guide.querySelector('a');back.href=article+'#read';back.textContent='原文、称量与专题说明 ↗';guide.hidden=false;
 }
 if(context?.case_id==='danoise' && context.branch==='series') {
   const article='/knowledge/cases/danoise';
   const link=document.createElement('a');link.href=article+'#spectra';link.textContent='时间与工况依据';
   const scope=document.createElement('span');scope.textContent='案例初始配置 · 65 帧 Fe K 边谱，按名义曝光中点排序。';
   note.append(scope,link);note.hidden=false;
   const back=guide.querySelector('a');back.href=article+'#read';back.textContent='原文与逐帧批注 ↗';guide.hidden=false;
 }
 if(context?.case_id==='iron-blind') {
   const link=document.createElement('a');link.href='/knowledge/cases/iron-oxide#blind-method';link.textContent='盲测配置与判据';
   const scope=document.createElement('span');scope.textContent='盲测案例 · 沿用作者归一化谱。';
   note.append(scope,link);note.hidden=false;
   const back=guide.querySelector('a');back.href='/knowledge/cases/iron-oxide#blind-sources';back.textContent='独立表征出处 ↗';guide.hidden=false;
 }
 if(context?.case_id==='iron-scored') {
   const root='/knowledge/cases/iron-oxide';
   const link=document.createElement('a');link.href=root+'#blind-batch3-method';link.textContent='第三批盲测判据';
   const scope=document.createElement('span');scope.textContent='第三批盲测 · 沿用作者的 Fe K 边吸收谱。';
   note.append(scope,link);note.hidden=false;
   const back=guide.querySelector('a');back.href=root+'#blind-batch3-sources';back.textContent='原文与独立粉末 XRD ↗';guide.hidden=false;
 }
 if(context?.case_id==='iron-ore-holdout' && context.branch==='same-batch' && ['S1','S2'].includes(context.dataset)) {
   const article='/knowledge/cases/iron-oxide?ore-session='+context.dataset;
   const link=document.createElement('a');link.href=article+'#ore-holdout-method';link.textContent='留出试样判据';
   const scope=document.createElement('span');scope.textContent='天然铁矿 · 同批参考，沿用归档能轴。';
   note.append(scope,link);note.hidden=false;
   const back=guide.querySelector('a');back.href=article+'#ore-holdout-sources';back.textContent='原文与独立表征 ↗';guide.hidden=false;
 }
 if(context?.case_id==='iron-tailings' && context.branch==='same-study-reference' && /^B(?:0[1-9]|1[0-2])$/.test(context.dataset)) {
   const article='/knowledge/cases/iron-oxide?tailings-sample='+context.dataset;
   const link=document.createElement('a');link.href=article+'#iron-tailings-method';link.textContent='尾矿盲测判据';
   const scope=document.createElement('span');scope.textContent='铁矿尾矿 · 同研究参比，沿用作者能标。';
   note.append(scope,link);note.hidden=false;
   const back=guide.querySelector('a');back.href=article+'#iron-tailings-sources';back.textContent='原文与独立 XRD ↗';guide.hidden=false;
 }
 if(context?.case_id==='iron-reference-library' && /^T(?:0[1-9]|1[0-2])$/.test(context.dataset)
    && ['same-study','bsrf','kek'].includes(context.branch)) {
   const params=new URLSearchParams({'reference-sample':context.dataset,'reference-group':context.branch});
   const article='/knowledge/cases/iron-oxide?'+params;
   const link=document.createElement('a');link.href=article+'#reference-method';link.textContent='固定复算条件';
   const scope=document.createElement('span');
   scope.textContent='参考谱转移复核 · 固定能轴，对比磁铁矿参考。';
   note.append(scope,link);note.hidden=false;
   const back=guide.querySelector('a');back.href=article+'#reference-sources';back.textContent='参考谱记录 ↗';guide.hidden=false;
 }
 if(context?.case_id==='iron-blind2') {
   const link=document.createElement('a');link.href='/knowledge/cases/iron-oxide#blind-batch2-method';link.textContent='第二批校准与判据';
   const scope=document.createElement('span');scope.textContent='第二批盲测 · 使用独立铁箔和固定近边窗口。';
   note.append(scope,link);note.hidden=false;
   const back=guide.querySelector('a');back.href='/knowledge/cases/iron-oxide#blind-batch2-sources';back.textContent='来源与独立表征 ↗';guide.hidden=false;
 }
 if(context?.case_id==='exafs-znse') {
   const link=document.createElement('a');link.href='/knowledge/cases/exafs-znse#spectra';link.textContent='原始谱与路径设置';
   const scope=document.createElement('span');scope.textContent='ZnSe 案例 · 由透射计数预处理，载入已审查的第一壳层路径。';
   note.append(scope,link);note.hidden=false;
   const back=guide.querySelector('a');back.href='/knowledge/cases/exafs-znse#read';back.textContent='原文与教学批注 ↗';guide.hidden=false;
 }
 const ids=new Set(p.datasets.map(d=>d.id));const mapped=p.datasets.filter(d=>d.metadata?.mapping_source_dataset_id && ids.has(d.metadata.mapping_source_dataset_id));if(selectAll)p.datasets.filter(d=>!mapped.includes(d)&&!d.metadata?.guided_reference).forEach(d=>S.selected.add(d.id));S.selected=new Set([...S.selected].filter(x=>ids.has(x)));S.references=new Set([...S.references].filter(x=>ids.has(x)));S.standards=new Set([...S.standards].filter(x=>ids.has(x)));
 $('workspace').hidden=false;$('project-title').textContent=p.title;$('project-meta').textContent=`${p.datasets.length-mapped.length} 条光谱${mapped.length?' · '+mapped.length+' 份列映射记录':''}${p.metadata.not_experimental_data?' · 合成数据，非实验':''}`;$('save-project').disabled=S.busy;
 const oldEdit=$('edit-dataset').value;$('edit-dataset').innerHTML=p.datasets.map(d=>`<option value="${esc(d.id)}">${esc(d.filename)}</option>`).join('');if(ids.has(oldEdit))$('edit-dataset').value=oldEdit;
 for(const [id,items,empty]of [['model',p.models,'请选择已有模型'],['calibration-reference',p.datasets,'不增加绝对能量校准']]){const value=$(id).value;$(id).innerHTML=`<option value="">${empty}</option>`+items.map(x=>`<option value="${esc(x.id)}">${esc(x.title||x.label||x.name||x.filename||x.id)}</option>`).join('');if(items.some(x=>x.id===value))$(id).value=value;}
 const workflows=p.metadata.automation_runs||[];
 bindWorkflow(selectAll?workflows.at(-1):workflows.find(w=>w.id===S.workflow?.id));
 if(selectAll&&S.workflow){loadWorkflowControls(S.workflow);inlineIntentBase={projectId:p.id,controls:intentFromControls(),intent:S.workflow.intent};}
 else if(selectAll&&starter)applyInlineRecipe(p);
 else if(previous&&previous!==p.id)loadWorkflowControls({intent:{task:$('task').value,dataset_ids:[...S.selected]}},null);
 renderData();renderMetadata();renderStateTable();renderTask();renderOutput();busy(S.busy);
}
function renderData(){if(!S.project)return;const calScope=new Set([...document.querySelectorAll('[data-cal-target]:checked')].map(x=>x.dataset.calTarget));$('datasets').innerHTML=S.project.datasets.filter(d=>!d.metadata?.mapping_source_dataset_id || S.selected.has(d.id) || S.references.has(d.id) || S.standards.has(d.id) || !S.project.datasets.some(src=>src.id===d.metadata.mapping_source_dataset_id)).map(d=>{const role=S.references.has(d.id)?'reference':S.standards.has(d.id)?'standard':S.selected.has(d.id)?'sample':'unused';return `<div class="dataset ${role==='sample'?'selected':''}"><span class="dataset-name" title="${esc(d.filename)}">${esc(d.filename)}</span><small>${esc(d.element||'元素未声明')} ${esc(d.edge||'')} · ${d.kind==='chi'?'χ(k)':'μ(E)'}</small><label class="sr-only" for="role-${esc(d.id)}">${esc(d.filename)}的用途</label><select id="role-${esc(d.id)}" data-role="${esc(d.id)}"><option value="sample" ${role==='sample'?'selected':''}>样品</option><option value="reference" ${role==='reference'?'selected':''}>组分参考</option><option value="standard" ${role==='standard'?'selected':''}>校准标准</option><option value="unused" ${role==='unused'?'selected':''}>本次不分析</option></select></div>`;}).join('');
 document.querySelectorAll('[data-role]').forEach(x=>x.onchange=action(async()=>{S.selected.delete(x.dataset.role);S.references.delete(x.dataset.role);S.standards.delete(x.dataset.role);if(x.value==='sample')S.selected.add(x.dataset.role);if(x.value==='reference')S.references.add(x.dataset.role);if(x.value==='standard')S.standards.add(x.dataset.role);invalidate();renderData();renderStateTable();renderTask();await preflight();}));
 $('calibration-targets').innerHTML=S.project.datasets.filter(d=>S.selected.has(d.id)||(['xanes','series'].includes($('task').value)&&S.references.has(d.id))).map(d=>`<label class="check"><input type="checkbox" data-cal-target="${esc(d.id)}" ${calScope.has(d.id)?'checked':''}>${esc(d.filename)}</label>`).join('');document.querySelectorAll('[data-cal-target]').forEach(x=>x.onchange=()=>{if(S.busy)return;clearConfirmations();});busy(S.busy);
}
function renderTask(){const task=$('task').value;$('analyze').textContent=({process:'处理光谱',xanes:'分析近边谱',exafs:'开始结构拟合',series:'分析多谱',plot:'生成科研图'})[task];const ops=S.operations||[];const hasModel=task==='exafs'||(task==='series'&&ops.includes('structural_fit'));const hasRefs=['xanes','series'].includes(task)&&ops.includes('lcf');$('reference-panel').hidden=!hasRefs;$('model-panel').hidden=!hasModel;$('series-panel').hidden=task!=='series';$('joint-panel').hidden=!(hasModel&&S.selected.size>1&&(task==='exafs'||$('series-relation').value==='joint_existing'));$('repeat-panel').hidden=!['process','xanes'].includes(task);$('calibration-panel').hidden=task==='plot';$('task-help').hidden=false;$('task-help').textContent=modeBasis(task);refreshChoices();renderGeometryControls();renderDetectorControls();}
function syncAnswers(values){const mapping={'model_id':'model','conditions.reference_applicability_confirmed':'references-confirmed','conditions.reference_applicability_note':'reference-note','conditions.joint_applicability_confirmed':'joint-confirmed','conditions.joint_applicability_note':'joint-note','conditions.independent_repeats_confirmed':'independent-repeats','conditions.independent_repeats_note':'repeats-note','conditions.state_key':'state-key','series.relation':'series-relation','series.merge_repeats':'merge-repeats','conditions.reference_calibration.reference_dataset_id':'calibration-reference','conditions.reference_calibration.target_energy_eV':'calibration-energy','conditions.reference_calibration.standard_confirmed':'calibration-confirmed','conditions.reference_calibration.note':'calibration-note'};function visit(obj,prefix=''){for(const [key,value]of Object.entries(obj)){const path=prefix?prefix+'.'+key:key;if(path==='reference_ids'){S.references=new Set(value);renderData();}else if(mapping[path]){const el=$(mapping[path]);if(el.type==='checkbox')el.checked=value===true;else el.value=value??'';}else if(path==='conditions.reference_calibration.apply_to_dataset_ids'){document.querySelectorAll('[data-cal-target]').forEach(el=>el.checked=value.includes(el.dataset.calTarget));}else if(value&&typeof value==='object'&&!Array.isArray(value))visit(value,path);else setDeep(S.overrides,path,value);}}visit(values);renderTask();}
function intent(){
 const value=inlineIntent(intentFromControls());
 if(advancedIntent && advancedIntent.project===S.project?.id && advancedIntent.mode===value.task){
   const ids=new Set([...value.dataset_ids,...(value.reference_ids||[])]);
   value.dataset_overrides=Object.fromEntries(Object.entries(advancedIntent.scans).filter(([id])=>ids.has(id)));
   value.processing_overrides={};
   if(advancedIntent.fit) value.fit={...value.fit,transform_overrides:Object.fromEntries(Object.entries(advancedIntent.fit).filter(([id])=>ids.has(id)))};
   if(advancedIntent.lcf){value.lcf={...value.lcf,...advancedIntent.lcf};if(value.lcf.window_eV===null)delete value.lcf.window_eV;}
 }
 const pairs=selectedGeometryPairs();
 const repeats=selectedDetectorPairs();
 if(value.task!=='plot' && Object.keys(repeats).length){
   value.conditions={...value.conditions,detector_repeats:repeats};value.guided_version=2;
 }else if(value.conditions)delete value.conditions.detector_repeats;
 if(value.task!=='plot' && Object.keys(pairs).length){value.conditions={...value.conditions,geometry_controls:pairs};value.guided_version=2;}
 else if(value.conditions)delete value.conditions.geometry_controls;
 const target=$('target-reference').value;
 if(value.requested_operations?.includes('lcf') && target && value.reference_ids?.includes(target)) {
   value.lcf={...value.lcf,target_reference_id:target};
 } else if(value.lcf) delete value.lcf.target_reference_id;
 const pinned=inlineIntentBase?.projectId===S.project?.id && inlineIntentBase.intent.task===value.task;
 if(!pinned || advancedIntent || inlineIntentBase.intent.guided_version) value.guided_version=2;
 return value;
}
function intentFromControls(){const task=$('task').value,c={},i={task,dataset_ids:[...S.selected],reference_ids:['xanes','series'].includes(task)&&operationSelection().includes('lcf')?[...S.references]:[],requested_operations:operationSelection(),conditions:c};if(operationSelection().includes('structural_fit'))i.model_id=$('model').value||null;
 if(['xanes','series'].includes(task)&&operationSelection().includes('lcf')){c.reference_applicability_confirmed=$('references-confirmed').checked;c.reference_applicability_note=$('reference-note').value;}
 if(['exafs','series'].includes(task)){c.joint_applicability_confirmed=$('joint-confirmed').checked;c.joint_applicability_note=$('joint-note').value;}
 if(task==='series'){c.state_key=$('state-key').value;i.series={relation:$('series-relation').value};}
 if(['process','xanes'].includes(task)){i.series={merge_repeats:$('merge-repeats').checked};if(i.series.merge_repeats){c.independent_repeats_confirmed=$('independent-repeats').checked;c.independent_repeats_note=$('repeats-note').value;}}
 if(task!=='plot'&&$('calibration-reference').value)c.reference_calibration={reference_dataset_id:$('calibration-reference').value,target_energy_eV:Number($('calibration-energy').value),standard_confirmed:$('calibration-confirmed').checked,note:$('calibration-note').value,apply_to_dataset_ids:[...document.querySelectorAll('[data-cal-target]:checked')].map(x=>x.dataset.calTarget)};
 const result=merge(i,structuredClone(S.overrides));
 if(i.requested_operations.includes('decomposition')){
   const bounds=$('decomp-window').value.trim();
   if(bounds){const vals=bounds.split(/[\s,，]+/).map(Number);if(vals.length!==2||!vals.every(Number.isFinite)||vals[0]>=vals[1])throw Error('共同能区需填写两个递增的能量值。');result.decomposition_window_eV=vals;}
   result.decomposition_components=Number($('decomp-count').value);
 }
 if(i.requested_operations.includes('preedge')){
   const bounds={};for(const [key,id] of Object.entries({left_eV:'pe-left',peak_eV:'pe-peak',right_eV:'pe-right'})){
     const text=$(id).value.trim();const v=text?text.split(/[\s,，]+/).map(Number):[];bounds[key]=v.every(Number.isFinite)?v:[];
   } result.preedge_windows=bounds;
 }
 if(i.requested_operations.includes('lcf')) result.lcf={...result.lcf,normalization_ordinate:$('lcf-ordinate').value};
if(result.dataset_overrides){
 const scope=new Set([...result.dataset_ids,...result.reference_ids]);
 result.dataset_overrides=Object.fromEntries(Object.entries(result.dataset_overrides).filter(([id])=>scope.has(id)));
}
if(result.calibration_ids){const selected=new Set([...S.selected,...S.references]);result.calibration_ids=Object.fromEntries(Object.entries(result.calibration_ids).filter(([id])=>selected.has(id)));}return result;
}
async function preflight(){const token=++S.checkToken;window.WebXASRecommendations?.clear();renderPreflightQuality(null);if(!S.project||!S.selected.size){$('next-condition').hidden=true;S.plan=null;renderAdvanced(null);$('questions').innerHTML='<p class="hint">请选择至少一条样品谱。</p>';$('analyze').disabled=true;return null;}$('next-condition').hidden=true;const rev=S.project.revision;const pid=S.project.id;$('analyze').disabled=true;$('plan-summary').textContent='正在检查数据与适用条件…';const plan=await api(auto('/preflight'),json({expected_revision:rev,intent:intent(),include_guidance:true}));if(token!==S.checkToken||pid!==S.project.id||rev!==S.project.revision)return null;S.plan=plan;renderFeatures();renderAdvanced(plan);window.WebXASRecommendations?.render(plan);busy(S.busy);
 const facts=plan.facts||[];$('fact-summary').innerHTML=[...S.selected].map(id=>{const d=S.project.datasets.find(d=>d.id===id);const mapping=facts.find(f=>f.dataset_id===id&&f.key==='mapping');return `<div class="fact-row">${esc(d.filename)}<br><span class="hint">${esc(d.element||'元素未声明')} ${esc(d.edge||'')} · ${d.kind==='chi'?'χ(k)': 'μ(E)'} · ${esc(mapping?.unit||d.mapping.energy_unit)}${mapping?' · 列定义已检查':''}</span></div>`;}).join('');
 const blockers=plan.questions.filter(q=>q.blocking);$('next-condition').hidden=document.body.dataset.stage!=='config'||!blockers.length;const first=blockers[0]?.code==='reference_applicability'?(blockers.find(q=>q.code==='reference_identity')||blockers[0]):blockers[0];$('questions').innerHTML=first?`<div class="question"><p>${esc(first.message)}</p><p class="hint">${esc(first.dataset_id?S.project.datasets.find(d=>d.id===first.dataset_id)?.filename||'':'当前任务')}${blockers.length>1?` · 共 ${blockers.length} 项待补，逐项检查`:''}</p><button id="resolve-question">补充必要信息 →</button></div>`:plan.questions.filter(q=>!q.blocking&&q.code==='edge_identity_missing').map(q=>`<p class="question info">${esc(q.message)}</p>`).slice(0,1).join('');if(first)renderBlocker(first);placeCurrentQuestion(Boolean(first));$('plan-summary').textContent=blockers.length?'':plan.plan_summary;$('analyze').disabled=S.busy||blockers.length>0;renderPlan();renderPreflightQuality(plan);rememberWorkbenchDraft();showSavedState();return plan;
}
function renderPlan(){if(!S.plan)return;const names={kind:'数据类型',element:'吸收元素',edge:'吸收边',mapping:'列与单位',processing_state:'处理状态',conditions:'测量条件'};$('plan-details').innerHTML=`<p>${esc(S.plan.plan_summary)}</p><p class="hint">策略 ${esc(S.plan.policy_version)} · 项目版本 ${S.plan.revision}。实际数值设置在运行后保存。</p><table><tbody>${S.plan.facts.map(f=>`<tr><th>${esc(names[f.key]||f.key)}</th><td>${esc(typeof f.value==='object'?JSON.stringify(f.value):f.value??'未声明')}</td><td>${esc(f.source)}</td></tr>`).join('')}</tbody></table>`;}
function showQuestion(q){S.question=q;$('question-title').textContent='补充必要信息';$('question-message').textContent=q.message;$('question-error').hidden=true;const p=q.preview;$('question-preview').innerHTML=p?`<table><thead><tr>${p.columns.map((v,i)=>`<th>${i+1} · ${esc(v)}</th>`).join('')}</tr></thead><tbody>${p.rows.map(r=>`<tr>${r.map(v=>`<td>${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table>`:'';
 $('question-fields').innerHTML=(q.fields||[]).map((f,n)=>{const column=/^dataset\.mapping\.(energy|signal|reference)$/.test(f.path);const value=column?Number(f.value)+1:f.value;const label=column?f.label.replace('从 0 起','从 1 起'):f.label;let control;const options=f.options||[];if(f.type==='boolean')control=`<input id="q-${n}" type="checkbox" ${value===true?'checked':''}>`;else if(f.type==='multiselect')control=`<select id="q-${n}" multiple>${options.map(o=>`<option value="${esc(o.value)}" ${(value||[]).includes(o.value)?'selected':''}>${esc(S.project.datasets.find(d=>d.id===o.value)?.filename||o.label)}</option>`).join('')}</select>`;else if(f.type==='select')control=`<select id="q-${n}"><option value="">请选择</option>${options.map(o=>`<option value="${esc(o.value)}" ${String(value??'')===String(o.value)?'selected':''}>${esc(S.project.models.find(m=>m.id===o.value)?.title||S.project.models.find(m=>m.id===o.value)?.label||o.label)}</option>`).join('')}</select>`;else control=`<input id="q-${n}" type="${['integer','number'].includes(f.type)?'number':'text'}" ${f.type==='number'?'step="any"':''} value="${esc(value??'')}">`;return `<label ${f.type==='boolean'?'class="check"':''}>${f.type==='boolean'?control:''}${esc(label)}${f.type==='boolean'?'':control}</label>`;}).join('');$('question-form').hidden=!(q.fields||[]).length;
 if(!q.fields?.length)$('question-fields').innerHTML='';openDialog('question-dialog');
}
async function saveQuestion(){const q=S.question;let d=q.dataset_id?structuredClone(S.project.datasets.find(x=>x.id===q.dataset_id)):null;const overrides={};for(let n=0;n<q.fields.length;n++){const f=q.fields[n],el=$('q-'+n);let v=f.type==='boolean'?el.checked:f.type==='multiselect'?[...el.selectedOptions].map(o=>o.value):el.value;if(['integer','number'].includes(f.type)){if(v==='')throw Error('请填写 '+f.label);v=Number(v);}if(f.type==='select'&&f.options.some(o=>typeof o.value==='number')){if(v==='')throw Error('请选择 '+f.label);v=Number(v);}if(/^dataset\.mapping\.(energy|signal|reference)$/.test(f.path))v-=1;if(f.path.startsWith('dataset.conditions.')&&/_(K|V|s)$/.test(f.path)&&v!==''){v=Number(v);if(!Number.isFinite(v))throw Error('状态必须是有限数值');}if(f.path.startsWith('dataset.')&&d)setDeep(d,f.path.slice(8),v);else if(f.path.startsWith('intent.'))setDeep(overrides,f.path.slice(7),v);}
 if(d){clearConfirmations();setProject(await api(pro('/datasets/'+d.id),{...json({expected_revision:S.project.revision,dataset:d}),method:'PATCH'}));}syncAnswers(overrides);closeDialog('question-dialog');S.dirty=true;renderOutput();await preflight();}
function metadataMapping(dataset) {
  if(dataset.metadata.mapping_confirmed===true ||
      S.plan?.project_id!==S.project?.id || S.plan.revision!==S.project.revision)
    return dataset.mapping;
  const resolved=S.plan.facts?.find(f=>f.dataset_id===dataset.id && f.key==='mapping');
  return resolved?.value||dataset.mapping;
}
function renderMetadata(){const d=S.project?.datasets.find(d=>d.id===$('edit-dataset').value);if(!d)return;readAxisEditor(d);const mapping=metadataMapping(d);for(const [id,v]of Object.entries({element:d.element||'',edge:d.edge||'',kind:d.kind,'sample-identity':d.sample_id||'',unit:mapping.energy_unit,mode:mapping.mode,'energy-column':mapping.energy+1,'signal-column':mapping.signal+1,'reference-column':mapping.reference+1,'input-weight':d.metadata.input_kweight||0,'external-note':d.metadata.external_processing_note||''}))$(id).value=v;$('weight-confirmed').checked=d.metadata.input_kweight_confirmed===true;$('mapping-confirmed').checked=d.metadata.mapping_confirmed===true;$('chi-panel').hidden=d.kind!=='chi';}
async function saveMetadata(){const d=structuredClone(S.project.datasets.find(d=>d.id===$('edit-dataset').value));d.element=$('element').value.trim()||null;d.edge=$('edge').value||null;d.kind=$('kind').value;d.sample_id=$('sample-identity').value.trim()||null;const mapping={energy:Number($('energy-column').value)-1,signal:Number($('signal-column').value)-1,reference:Number($('reference-column').value)-1,mode:$('mode').value,energy_unit:$('unit').value};const suggested=metadataMapping(d);
const confirmed=$('mapping-confirmed').checked;
if(!confirmed && Object.entries(mapping).some(([key,value])=>suggested[key]!==value))
  throw Error('修改列定义后，请根据文件或测量记录确认。');
if(confirmed)d.mapping=mapping;
d.metadata.mapping_confirmed=confirmed;d.metadata.input_kweight=Number($('input-weight').value);d.metadata.input_kweight_confirmed=$('weight-confirmed').checked;d.metadata.external_processing_note=$('external-note').value;writeAxisEditor(d);invalidate();setProject(await api(pro('/datasets/'+d.id),{...json({expected_revision:S.project.revision,dataset:d}),method:'PATCH'}));closeDialog('metadata-dialog');await preflight();}
function renderStateTable(){
 const menu=$('state-key');
 if (!S.project) return;
 chooseStateAxis([...S.selected],menu.dataset.auto==='true' ? '' : menu.value);
 const key=menu.value;
 $('save-states').hidden=!key;
 if (!key) { $('state-table').replaceChildren(); return; }
 const group=S.project.datasets.filter(d=>S.selected.has(d.id));
 const numeric=Object.hasOwn(stateAxes,key)||group.some(d=>typeof d.conditions[key]==='number');
 const body=group.map(d=>{
   const val=esc(d.conditions[key]??'');
   return '<tr><td>'+esc(d.filename)+'</td><td><input '+(numeric?'type="number" step="any"':'type="text"')+
     ' data-state="'+esc(d.id)+'" aria-label="'+esc(d.filename)+'的状态" value="'+val+'"></td></tr>';
 }).join('');
 $('state-table').innerHTML='<table><thead><tr><th>样品</th><th>'+esc(menu.selectedOptions[0].textContent)+
   '</th></tr></thead><tbody>'+body+'</tbody></table>';
 busy(S.busy);
}
async function saveStates(){
 const key=$('state-key').value;
 if (!key) return;
 const updates=[...document.querySelectorAll('[data-state]')].filter(el=>el.value!==el.defaultValue).map(el=>{
   const raw=el.value.trim(),value=el.type==='number'&&raw!==''?Number(raw):raw;
   if (el.validity.badInput || (typeof value==='number'&&!Number.isFinite(value))) throw Error('状态必须是有限数值');
   return {id:el.dataset.state,value};
 });
 if (!updates.length) return;
 invalidate();
 for(const {id,value} of updates){
   const d=structuredClone(S.project.datasets.find(d=>d.id===id));
   if(value==='')delete d.conditions[key];else d.conditions[key]=value;
   setProject(await api(pro('/datasets/'+id),{...json({expected_revision:S.project.revision,dataset:d}),method:'PATCH'}));
 }
 status('状态已保存。');await preflight();
}
let exportProfile='nature';
function style(){return {profile:exportProfile,layout:$('layout').value,dpi:Number($('dpi').value),language:$('language').value||'en',font_size:$('font-size').value?Number($('font-size').value):null,linewidth:Number($('line-width').value),palette:$('palette').value,legend:$('show-legend').checked};}
function applyStyle(s){
  exportProfile=s.profile||'classic';
  for(const [key,id] of Object.entries({layout:'layout',dpi:'dpi',language:'language',font_size:'font-size',linewidth:'line-width',palette:'palette'}))if(key in s)$(id).value=s[key]??'';
  if('legend' in s)$('show-legend').checked=s.legend;
  $('font-size').min=exportProfile==='nature'?5:8;
  $('font-size').max=exportProfile==='nature'?7:24;
  $('line-width').max=exportProfile==='nature'?1:4;
  const v=style();
  $('preset').value=v.layout==='presentation'?'presentation':exportProfile==='nature'?'paper':'classic';
  $('style-details').open=false;
  exportSummary();
}
function exportSummary(){const v=style(); const width=v.layout==='presentation'?'16:9':(v.layout==='single'?(exportProfile==='nature'?89:85):(exportProfile==='nature'?183:180))+' mm'; $('export-summary').textContent=width+' · '+v.dpi+' dpi · '+(exportProfile==='nature'?'Nature':'Times New Roman');}
function renderDifferenceControls(){
 const controls=$('difference-controls'), workflow=S.workflow;
 const ids=new Set(workflow?.processing_ids||[]);
 const spectra=S.project.processing.filter(p=>ids.has(p.id)&&p.arrays.energy&&p.arrays.norm);
 controls.hidden=spectra.length<2;
 if(controls.dataset.workflow===workflow?.id)return;
 controls.dataset.workflow=workflow?.id||'';
 const previous=S.delivery && S.delivery.workflow_id===workflow?.id?S.delivery.difference_pair:inlinePair(workflow,spectra);
 const options=spectra.map(p=>{
  const d=S.project.datasets.find(d=>d.id===p.dataset_id);
  const title=d?.metadata?.display_name||d?.filename||p.dataset_id;
  const suffix=spectra.filter(other=>S.project.datasets.find(d=>d.id===other.dataset_id)?.filename===d?.filename).length>1?` · ${p.id.slice(-6)}`:'';
  return `<option value="${esc(p.id)}">${esc(title+suffix)}</option>`;
 }).join('');
 for(const [index,id] of ['difference-sample','difference-reference'].entries()){
  $(id).innerHTML='<option value="">不生成</option>'+options;
  $(id).value=previous?.[index]||'';
 }
}
function differencePair(){
 if($('difference-controls').hidden||$('difference-controls').dataset.workflow!==S.workflow?.id||!selectedFamilies().includes('F02'))return null;
 const sample=$('difference-sample').value,reference=$('difference-reference').value;
 if(!sample&&!reference)return null;
 if(!sample||!reference||sample===reference)throw Error('请选择两条不同的归一化谱生成差谱。');
 return [sample,reference];
}
function preset(){const p=$('preset').value;if(p==='custom'){$('style-details').open=true;return;}applyStyle({profile:p==='paper'?'nature':'classic',layout:p==='presentation'?'presentation':'double',dpi:p==='presentation'?300:600,font_size:null,linewidth:p==='paper'?.75:1.1,palette:'okabe_ito',legend:true});}
function previewURL(f){return auto(`/deliveries/${encodeURIComponent(S.delivery.id)}/preview?filename=${encodeURIComponent(f.filename)}`);}
function shortTitle(f){const known={F01:'输入与背景检查',F02:'归一化谱',F03:'一阶导数',F04:'k 空间',F05:'R 空间',F06:'小波变换',F07:'拟合与残差',F08:'路径与结构',F09:'参考组分',F10:'状态趋势',F11:'参数相关性',F12:'处理概览'};return known[f.family]||Object.entries(known).find(([k])=>f.filename.includes(k))?.[1]||f.title||f.filename;}
function table(rows){return `<table><tbody>${rows.map(([k,v])=>`<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join('')}</tbody></table>`;}
function renderKnowledgeRunEvidence(workflow, delivery) {
  const panel = $('knowledge-run-evidence');
  panel.replaceChildren();
  panel.hidden = true;
  if (!workflow) return;
  const archived = delivery && delivery.workflow_id === workflow.id ? delivery.knowledge_context : null;
  const context = workflow.knowledge_context || archived;
  if (!context || typeof context.matches_recipe !== 'boolean') return;
  const topic = {
    'iron-oxide': ['/knowledge/cases/iron-oxide', '参考谱适用条件', '原文与独立对照'],
    'iron-blind': ['/knowledge/cases/iron-oxide', '盲测判据', '独立表征出处'],
    'iron-blind2': ['/knowledge/cases/iron-oxide', '第二批校准与判据', '第二批来源与独立表征'],
    'iron-scored': ['/knowledge/cases/iron-oxide', 'XRD 计分方法', '原文与独立粉末 XRD'],
    'iron-ore-holdout': ['/knowledge/cases/iron-oxide', '留出试样判据', '原文与独立表征'],
    'iron-tailings': ['/knowledge/cases/iron-oxide', '尾矿盲测判据', '原文与独立 XRD'],
    'iron-reference-library': ['/knowledge/cases/iron-oxide', '固定复算条件', '参考谱记录'],
    'danoise': ['/knowledge/cases/danoise', '时间与工况依据', '原文与逐帧批注'],
    'exafs-znse': ['/knowledge/cases/exafs-znse', '原始谱与路径设置', '原文与教学批注']
  }[context.case_id];
  if (!topic) return;
  const [path, ruleLabel, articleLabel] = topic;
  const links = [
    [context.url, '专题归档结果'],
    [context.rule_url, ruleLabel],
    [context.article_url, articleLabel]
  ];
  const available = [];
  for (const [href, label] of links) {
    if (typeof href !== 'string') continue;
    let url;
    try { url = new URL(href, location.origin); } catch { continue; }
    if (url.origin !== location.origin || url.pathname !== path) continue;
    if (context.case_id === 'iron-oxide' && ['paired', 'mdr'].includes(context.branch)) {
      url.searchParams.set('branch', context.branch);
    }
    const link = document.createElement('a');
    link.href = url.pathname + url.search + url.hash;
    link.textContent = label;
    available.push(link);
  }
  if (!available.length) return;
  const title = document.createElement('strong');
  title.textContent = context.matches_recipe ? '判断依据' : '来源案例（本次配置有改动）';
  if (context.case_id === 'iron-ore-holdout' && context.matches_recipe && ['S1','S2'].includes(context.dataset)) {
    const decision = document.createElement('span');
    decision.textContent = context.dataset === 'S2'
      ? '主分析 · 两类相暂不判定。磁铁矿的有符号系数为负。'
      : '补充分析 · 检出赤铁矿与铁尖晶石。';
    panel.append(title, decision, ...available);
  } else if (context.case_id === 'iron-tailings' && context.matches_recipe &&
             context.reference_span === 'requires_negative_coefficient') {
    const decision = document.createElement('span');
    decision.textContent = '物相暂不判定。有符号诊断需要负参比系数。';
    panel.append(title, decision, ...available);
  } else {
    panel.append(title, ...available);
  }
  panel.hidden = false;
}
function renderOutput(){updateWorkbenchView();const w=S.workflow;renderKnowledgeRunEvidence(w,S.delivery);renderQualityReport(w);const show=!!w;$('output-panel').hidden=!show;$('empty-state').hidden=show;$('input-panel').hidden=false;$('export').hidden=!show;$('show-previous').hidden=!S.delivery;$('stale-results').hidden=!(show&&S.dirty);$('assessment').textContent=show?stateLabel(w.state):'';if(!w){
   S.figures=[];
   for(const id of ['figure-list','figure-links','figure-count','issues','data-summary','method-summary','method-limitations','record','missing'])$(id).replaceChildren();
   $('large-image').removeAttribute('src');
   return;
 }
 $('result-summary').hidden=true;
 renderWorkflowIssues(w);
 renderFigureCards();$('download').disabled=S.busy||!S.delivery;
 const sources=w.provenance?.source_hashes||{};$('data-summary').innerHTML=table(Object.entries(sources).map(([id,hash])=>[S.project.datasets.find(d=>d.id===id)?.filename||id,'SHA256 '+hash]));const decisions=w.decisions||[];$('method-summary').innerHTML=table([['结果状态',stateLabel(w.state)],['分析目标',tasks[w.task]],['处理快照',w.processing_ids.length+' 项'],['拟合运行',w.fit_run_ids.length+' 项'],['数据来源',Object.keys(sources).length+' 份原始资产'],...decisions.map(x=>[({processing:'自动处理',input_mapping:'输入定义',calibration:'能量校准'}[x.stage]||x.stage),x.reason])])+resolvedSettings(w);$('method-limitations').innerHTML=[...new Set([...(w.issues||[]),...(S.delivery?.issues||[])].map(x=>x.message||String(x)))].map(x=>`<p class="hint">${esc(x)}</p>`).join('')||'<p class="hint">请结合测量条件、参考与模型适用范围解读结果。</p>';$('record').textContent=JSON.stringify(w,null,2);$('missing').innerHTML=(S.delivery?.missing||[]).map(x=>`<p class="hint">${esc(x.family)}：${esc(x.reason)}</p>`).join('')||'<p class="hint">当前交付无其他未完成项。</p>';
}
function tab(name){$('workspace').dataset.resultTab=name;for(const n of ['figures','data','methods']){$('tab-'+n).setAttribute('aria-selected',String(n===name));$('pane-'+n).hidden=n!==name;}}
function stageLabel(r){const s=r.heartbeat?.stage||'';if(s.startsWith('processing'))return '正在自动处理光谱 '+(s.match(/\d+\/\d+/)?.[0]||'');if(s.includes('scientific_figures'))return '正在生成图件与数据';if(s.includes('fit'))return '正在拟合与检查模型';if(s.includes('publishing'))return '正在保存结果';if(s.includes('reference')||s.includes('calibrat'))return '正在检查参考与校准';return({queued:'等待计算',running:'正在分析',cancelling:'正在取消',succeeded:'已完成'}[r.state]||'正在准备计算引擎');}
function pendingProjectJob(pid) {
  for (const key of ['webxas-auto-job:'+pid,'webxas-auto-job']) {
    try {
      const saved=JSON.parse(localStorage.getItem(key) || 'null');
      if (saved?.project===pid && saved.job?.job_id) return saved;
    } catch { /* Ignore an incomplete older browser record. */ }
  }
  return null;
}
async function waitJob(job) {
  const pid=S.project.id;
  const key='webxas-auto-job:'+pid;
  const jobURL=pro('/jobs/'+encodeURIComponent(job.job_id));
  S.job=job;
  updateWorkbenchView();
  localStorage.setItem(key,JSON.stringify({project:pid,job}));
  $('progress-panel').hidden=false;
  $('stage').textContent='等待计算';
  $('progress').removeAttribute('value');
  $('progress-context').textContent=(qualityGoals[$('task').value]||'光谱分析')+' · '+S.selected.size+' 条样品谱';
  $('cancel').disabled=false;
  let terminal=false;
  try {
    while(true) {
      const r=await api(jobURL);
      if(S.project?.id!==pid)throw Error('当前工程已切换，请返回原工程查看任务。');
      $('stage').textContent=stageLabel(r);
      if(r.heartbeat?.progress!=null)$('progress').value=r.heartbeat.progress;
      else $('progress').removeAttribute('value');
      if(['succeeded','failed','cancelled','timed_out','interrupted'].includes(r.state)) {
        if(r.state!=='succeeded'){terminal=true;
          if(r.state==='cancelled')throw Error('任务已取消。可以沿用当前光谱与设置，重新开始分析。');
          throw Error((r.error?.message || stateLabel(r.state))+'。可检查实验条件后重新运行。');
        }
        const result=await api(jobURL+'/result');
        terminal=true;
        return result;
      }
      await new Promise(resolve=>setTimeout(resolve,500));
    }
  } catch(error) {
    if(error.status===404 || error.status===410)terminal=true;
    throw error;
  } finally {
    S.job=null;
    if(terminal) {
      for(const storedKey of [key,'webxas-auto-job']) {
        try {
          const stored=JSON.parse(localStorage.getItem(storedKey) || 'null');
          if(stored?.project===pid && stored.job?.job_id===job.job_id)localStorage.removeItem(storedKey);
        } catch { /* Ignore unreadable legacy storage. */ }
      }
    }
    updateWorkbenchView();
    $('progress-panel').hidden=true;
  }
}
async function createDelivery(){const wasDirty=S.dirty;if(!selectedFamilies().length)throw Error('请至少选择一种图件');if(!S.workflow)throw Error('请先完成一次分析');const wid=S.workflow.id;renderDifferenceControls();const chosen=style();const j=await api(auto('/deliveries'),json({expected_revision:S.project.revision,workflow_id:wid,style:chosen,presentation:'individual',figure_families:selectedFamilies(),difference_pair:differencePair()}));const d=await waitJob(j);setProject(await api(pro('')));S.workflow=S.project.metadata.automation_runs.find(w=>w.id===wid);S.delivery=d;await hydrateDelivery();S.dirty=wasDirty;renderOutput();localStorage.setItem('webxas-ui-style-v2',JSON.stringify(chosen));$('export-status').textContent='图件已更新。';status('');$('output-change').hidden=true;}
async function analyze(){
  const pending=pendingProjectJob(S.project.id);
  if(pending){await resumeProjectJob(pending);await preflight();return;}
  if(!selectedFamilies().length)throw Error('请至少选择一种输出图件，再开始分析');
  const p=await preflight();
  if(!p||p.questions.some(q=>q.blocking))return;
  busy(true);status('正在自动分析…');
  rememberWorkbenchDraft();
  const j=await api(auto('/workflows'),json({expected_revision:S.project.revision,intent:p.effective_intent,plan_fingerprint:p.plan_fingerprint}));
  const w=await waitJob(j);
  tab('figures');
  setProject(await api(pro('')));
  bindWorkflow(S.project.metadata.automation_runs.find(x=>x.id===w.id));
  S.view='read';S.dirty=false;
  renderOutput();
  if(w.processing_ids?.length||w.fit_run_ids?.length) await createDelivery();
  else {await preflight();status('部分条件尚未满足，请查看说明。');}
  window.scrollTo({top:0,behavior:'instant'});
}
async function downloadResponse(r,name){if(!r.ok){let e=await r.json();throw Error(e.message||e.detail||'下载失败');}const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);}
async function createProject(){S.overrides={};S.operations=[];S.familyChoices=null;S.workflow=null;S.delivery=null;S.dirty=true;S.selected.clear();S.references.clear();S.standards.clear();setProject(await api('/api/pro/projects',json({title:'XAS 研究工程'})));}
async function upload(files,role='sample'){if(!files.length)return;busy(true);if(!S.project)await createProject();clearConfirmations();S.dirty=true;for(const file of files){status('正在导入 '+file.name);await previewInput(file);const form=new FormData();form.append('file',file);const old=new Set(S.project.datasets.map(d=>d.id));const p=await api(pro('/datasets?expected_revision='+S.project.revision),{method:'POST',body:form});if(role!=='geometry')p.datasets.filter(d=>!old.has(d.id)).forEach(d=>(role==='reference'?S.references:S.selected).add(d.id));setProject(p);}await preflight();status('数据已导入。');}
for(const id of ['upload-home','upload'])$(id).onclick=()=>{if(!S.busy)$('files').click();};$('files').onchange=action(async()=>{await upload([...$('files').files]);$('files').value='';});
for(const kind of ['dragover','dragleave','drop'])$('dropzone').addEventListener(kind,e=>{e.preventDefault();$('dropzone').classList.toggle('over',kind==='dragover');});$('dropzone').addEventListener('drop',action(e=>upload([...e.dataTransfer.files])));
$('project-menu').onclick=()=>openDialog('project-dialog');$('new-project').onclick=action(async()=>{await createProject();closeDialog('project-dialog');status('');});for(const id of ['open-project','open-home'])$(id).onclick=()=>{if(!S.busy)$('project-file').click();};
$('project-file').onchange=action(async()=>{const f=$('project-file').files[0];if(!f)return;busy(true);const form=new FormData();form.append('file',f);S.workflow=null;S.dirty=false;setProject(await api('/api/pro/projects/import',{method:'POST',body:form}),true);$('project-file').value='';await hydrateDelivery();renderOutput();closeDialog('project-dialog');if(S.delivery?.style)applyStyle(S.delivery.style);if(document.body.dataset.stage==='config')await preflight();status('工程已打开。');});
$('save-project').onclick=action(async()=>downloadResponse(await fetch(pro('/export?expected_revision='+S.project.revision),{method:'POST'}),'WebXAS-project.zip'));
$('demo').onclick=action(async()=>{closeDialog('project-dialog');busy(true);S.workflow=null;S.dirty=true;setProject(await api('/api/auto/demo',json({})),true);await preflight();status('已载入合成示例。');});
$('configure').onclick=action(async()=>{changeWorkbenchView('config');await preflight();});$('task').onchange=action(()=>selectAnalysisMode($('task').value));for(const id of ['model','series-relation','state-key','calibration-reference'])$(id).onchange=()=>{clearConfirmations();if(id==='model')delete S.overrides.model_recipe_id;if(id==='calibration-reference')S.overrides.calibration_ids={};renderTask();if(id==='state-key'){$('state-key').dataset.auto='false';if(S.overrides.series?.state_key)S.overrides.series.state_key=$('state-key').value;renderStateTable();}S.dirty=true;renderOutput();preflight().catch(e=>status(e.message));};watchScientificSettings();
$('edit-data').onclick=()=>{renderMetadata();openDialog('metadata-dialog');};$('edit-dataset').onchange=renderMetadata;$('kind').onchange=()=>{$('chi-panel').hidden=$('kind').value!=='chi';$('mapping-confirmed').checked=false;$('weight-confirmed').checked=false;};$('save-metadata').onclick=action(saveMetadata);$('save-states').onclick=action(saveStates);
for(const id of ['energy-column','signal-column','reference-column','mode','unit'])$(id).onchange=()=>$('mapping-confirmed').checked=false;
$('input-weight').onchange=()=>$('weight-confirmed').checked=false;
$('question-form').onsubmit=e=>{e.preventDefault();if(S.busy)return;action(async()=>{try{await saveQuestion();}catch(e){$('question-error').textContent=e.message;$('question-error').hidden=false;throw e;}})();};
$('review-settings').onclick=()=>{renderPlan();openDialog('plan-dialog');};$('show-previous').onclick=()=>{changeWorkbenchView('read');renderQualityReport(S.workflow);};$('analyze').onclick=action(analyze);$('cancel').onclick=async()=>{if(S.job){try{await api(pro('/jobs/'+S.job.job_id+'/cancel'),json({}));status('正在取消，已保存结果仍保留。');}catch(e){status(e.message);}}};
for(const select of [$('history'),$('session-history')].filter(Boolean))select.onchange=action(()=>openWorkflowHistory(select.value));
$('sample-filter').onchange=()=>{renderFigureCards();syncReadingSample($('sample-filter').value);};for(const n of ['figures','data','methods'])$('tab-'+n).onclick=()=>tab(n);
$('toggle-data').onclick=()=>{const compact=document.body.classList.toggle('compact-data');$('toggle-data').textContent=compact?'展开数据栏':'收起数据栏';};
$('export').onclick=action(async()=>{
 if(S.view==='read' && S.dirty && S.delivery){
   await downloadResponse(await fetch(auto('/deliveries/'+encodeURIComponent(S.delivery.id)+'/download')),'WebXAS-research-figures.zip');
   return;
 }
 exportSummary();renderDifferenceControls();$('export-status').textContent='';openDialog('export-dialog');});$('preset').onchange=preset;for(const id of ['layout','dpi','language','font-size','line-width','palette','show-legend'])$(id).onchange=()=>{$('preset').value='custom';exportSummary();};
function matchesDeliveryOptions(delivery){
 if (!delivery || delivery.workflow_id!==S.workflow?.id || delivery.presentation!=='individual') return false;
 if (JSON.stringify(delivery.difference_pair||null)!==JSON.stringify(differencePair())) return false;
 const families=[...(delivery.figure_families||[])].sort();
 if (JSON.stringify(families)!==JSON.stringify([...selectedFamilies()].sort())) return false;
 // Classic deliveries omit the default profile in their immutable manifest.
 const savedStyle={profile:'classic',...delivery.style};
 return Object.entries(style()).every(([key,value])=>savedStyle[key]===value);
}
$('redraw').onclick=action(async()=>{
 if(matchesDeliveryOptions(S.delivery)){$('export-status').textContent='当前图件已是所选样式。';return;}
 await createDelivery();
});
$('download').onclick=action(async()=>{
 if(!matchesDeliveryOptions(S.delivery))await createDelivery();
 await downloadResponse(await fetch(auto('/deliveries/'+S.delivery.id+'/download')),'WebXAS-research-figures.zip');
 $('export-status').textContent='下载已开始。';
});
$('regenerate').onclick=action(async()=>{if(!selectedFamilies().length)throw Error('请至少选择一种图件');await createDelivery();});
preset();try{const s=JSON.parse(localStorage.getItem('webxas-ui-style-v2')||'null');if(s)applyStyle(s);}catch{}renderTask();renderOutput();
async function resumeProjectJob(saved) {
  const result=await waitJob(saved.job);
  setProject(await api(pro('')));
  const workflowJob=saved.job.operation==='auto';
  const wid=workflowJob?result.id:result.workflow_id;
  const run=(S.project.metadata.automation_runs || []).find(w=>w.id===wid);
  if(!run)throw Error('任务对应的分析历史不存在');
  bindWorkflow(run);
  if(!workflowJob)S.delivery=result;
  let families=S.delivery?.figure_families;
  if(!families && workflowJob) {
    try {
      const draft=JSON.parse(sessionStorage.getItem('webxas-draft:'+S.project.id) || 'null');
      if(draft?.intent.task===run.task)families=draft.families;
    } catch { /* Use the normal mode defaults if needed. */ }
  }
  loadWorkflowControls(run,families);
  inlineIntentBase={projectId:S.project.id,controls:intentFromControls(),intent:run.intent};
  if(S.delivery?.style)applyStyle(S.delivery.style);
  S.view='read';S.dirty=false;tab('figures');
  if(workflowJob&&!S.delivery&&(run.processing_ids?.length||run.fit_run_ids?.length))await createDelivery();
  else await hydrateDelivery();
  renderOutput();
}
const initialProjectReady=(async()=>{
  const query=new URLSearchParams(location.search);
  const pid=query.get('project');
  const mode=query.get('mode');
  if(!pid){if(Object.hasOwn(tasks,mode))await selectAnalysisMode(mode);return;}
  busy(true);
  try {
    setProject(await api('/api/pro/projects/'+encodeURIComponent(pid)),true);
    const saved=pendingProjectJob(pid);
    if(saved) {
      await resumeProjectJob(saved);
      if(Object.hasOwn(tasks,mode)){await selectAnalysisMode(mode);return;}
    }
    else {
      if(query.get('run')){await openWorkflowHistory(query.get('run'));if(S.workflow?.id===query.get('run'))return;}
      if(query.get('edit')==='model')restoreEditorReturn(query);
      else restoreWorkbenchDraft();
      if(Object.hasOwn(tasks,mode)) {
        await selectAnalysisMode(mode);
        await hydrateDelivery();
        renderOutput();
        return;
      }
      await hydrateDelivery();
      if(S.view!=='config'&&S.delivery?.style)applyStyle(S.delivery.style);
    }
    renderOutput();
    if(document.body.dataset.stage==='config')await preflight();
  } catch(e) {
    $('error').textContent=e.message;$('error').hidden=false;
  } finally {busy(false);}
})();

enableInlineDemos(initialProjectReady).catch(()=>{ $('demo-tools').hidden=true; });
window.addEventListener('popstate',()=>{if(new URLSearchParams(location.search).get('project')!==S.project?.id)location.reload();});

async function previewInput(file){
 const text=await file.slice(0,160000).text();const rows=text.split(/\r?\n/).filter(l=>l.trim()&&!/^[#;%!*]/.test(l.trim())).map(l=>l.trim().split(/[\s,]+/).slice(0,2).map(Number)).filter(r=>r.length===2&&r.every(Number.isFinite));
 $('raw-preview').hidden=rows.length<2;if(rows.length<2)return;const xs=rows.map(r=>r[0]),ys=rows.map(r=>r[1]);const xmin=Math.min(...xs),xmax=Math.max(...xs),ymin=Math.min(...ys),ymax=Math.max(...ys);if(xmax===xmin||ymax===ymin)return;
 const points=rows.filter((_,i)=>i%Math.max(1,Math.floor(rows.length/300))===0).map(([x,y])=>`${4+(x-xmin)/(xmax-xmin)*262},${70-(y-ymin)/(ymax-ymin)*64}`).join(' ');
 $('raw-preview-svg').innerHTML=`<polyline points="${points}" fill="none" stroke="#536d92" stroke-width="1.4"/>`;$('raw-preview-name').textContent=file.name;$('raw-preview-caption').textContent='前两列预览';
}

async function hydrateDelivery(){if(!S.delivery)return;const pid=S.project.id,id=S.delivery.id;const snapshot=await api(auto('/deliveries/'+encodeURIComponent(id)+'/figures'));if(S.project.id===pid&&S.delivery?.id===id)S.delivery={...S.delivery,...snapshot};}
