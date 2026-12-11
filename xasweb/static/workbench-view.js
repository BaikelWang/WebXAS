'use strict';

function workflowDelivery(workflow) {
  const deliveries=S.project.metadata.automation_deliveries || [];
  return workflow ? deliveries.filter(d=>d.workflow_id===workflow.id).at(-1) || null : null;
}

function bindWorkflow(workflow) {
  const delivery=workflowDelivery(workflow);
  S.workflow=workflow || null;
  // Keep the hydrated figure manifest during unrelated project revision updates.
  if (!delivery || delivery.id!==S.delivery?.id) S.delivery=delivery;
}

function renderSessionHistory() {
  const runs=S.project?.metadata.automation_runs || [];
  const label=$('session-history-label');
  if (label) label.hidden=!runs.length;
  const current=S.view==='config' ? '' : S.workflow?.id || '';
  for (const select of [$('history'),$('session-history')].filter(Boolean)) {
    const placeholder=new Option(runs.length?'选择一次分析记录':'暂无分析记录','');
    placeholder.disabled=true;
    select.replaceChildren();
    if (select.id==='session-history') select.add(placeholder);
    for (let i=runs.length-1;i>=0;i--) {
      const run=runs[i];
      select.add(new Option(runHistoryLabel(run,i),run.id));
    }
    if (select.id==='history') select.add(placeholder);
    select.value=current;
  }
}

async function openWorkflowHistory(id) {
  const run=(S.project?.metadata.automation_runs || []).find(w=>w.id===id);
  if (!run) return;
  bindWorkflow(run);
  S.dirty=false;
  S.view='read';
  S.question=null;
  delete $('difference-controls').dataset.workflow;
  $('sample-filter').value='';
  $('output-change').hidden=true;
  loadWorkflowControls(run);
  inlineIntentBase={projectId:S.project.id,controls:intentFromControls(),intent:run.intent};
  if (S.delivery?.style) applyStyle(S.delivery.style);
  tab('figures');
  renderOutput();
  await hydrateDelivery();
  renderOutput();
  if ($('project-dialog').open) closeDialog('project-dialog');
  showSavedState();
}

function rememberWorkbenchDraft() {
  if (!S.project || !S.project.datasets.length || S.job) return;
  try {
    const draft={revision:S.project.revision,workflow:S.workflow?.id,view:S.view || document.body.dataset.stage,
      dirty:S.dirty,intent:intent(),references:[...S.references],standards:[...S.standards],
      families:selectedFamilies(),style:style()};
    sessionStorage.setItem('webxas-draft:'+S.project.id,JSON.stringify(draft));
  } catch { /* Browser storage and unfinished numeric fields are optional. */ }
}

function restoreWorkbenchDraft() {
  let draft;
  try {draft=JSON.parse(sessionStorage.getItem('webxas-draft:'+S.project.id) || 'null');} catch {return;}
  if (!draft || !Object.hasOwn(tasks,draft.intent?.task)) return;
  const run=(S.project.metadata.automation_runs || []).find(w=>w.id===draft.workflow);
  if (draft.workflow && (!run || run.task!==draft.intent.task)) return;
  const known=new Set(S.project.datasets.map(d=>d.id));
  if (draft.revision!==S.project.revision) {
    if (draft.view==='read' && run) {
      bindWorkflow(run);
      loadWorkflowControls(run);
      inlineIntentBase={projectId:S.project.id,controls:intentFromControls(),intent:run.intent};
      S.view='read';S.dirty=false;
    } else {
      bindWorkflow(null);
      const task=draft.intent.task;
      const dataset_ids=(draft.intent.dataset_ids || []).filter(id=>known.has(id));
      loadWorkflowControls({intent:{task,dataset_ids,requested_operations:task==='exafs'?['structural_fit']:[]}},null);
      S.view='config';S.dirty=true;
      status('工程已更新，请核对当前样品和分析设置。');
    }
    return;
  }
  bindWorkflow(run);
  loadWorkflowControls({intent:draft.intent},draft.families);
  if (draft.references) S.references=new Set(draft.references.filter(id=>known.has(id)&&!S.selected.has(id)));
  if (draft.standards) S.standards=new Set(draft.standards.filter(id=>known.has(id)&&!S.selected.has(id)&&!S.references.has(id)));
  renderData();
  inlineIntentBase={projectId:S.project.id,controls:intentFromControls(),intent:draft.intent};
  if (draft.style) applyStyle(draft.style);
  S.view=draft.view==='read' && run ? 'read' : 'config';
  S.dirty=draft.dirty;
}

function updateEditorLinks() {
  const project = S.project;
  if (!project) return;
  const query = new URLSearchParams({project:project.id});
  if ($('model').value) query.set('model', $('model').value);
  $('model-expert').href = '/pro?' + query + '#model-section';
}

async function acceptInlineModel(projectId,modelId) {
  if (S.busy || S.job || S.project?.id!==projectId ||
      !['series','exafs'].includes($('task').value) || !operationSelection().includes('structural_fit')) {
    throw Error('当前工程或拟合模式已变化，请返回模型设置。');
  }
  busy(true);
  try {
    const project=await api('/api/pro/projects/'+encodeURIComponent(projectId));
    if (S.project?.id!==project.id || project.id!==projectId || !project.models.some(m=>m.id===modelId)) {
      throw Error('在当前工程找不到此模型版本，请重新选择。');
    }
    const previous=$('model').value;
    setProject(project);
    $('model').value=modelId;
    if (modelId!==previous || S.overrides.model_recipe_id) {
      delete S.overrides.model_recipe_id;
      delete S.overrides.fit;
      $('joint-confirmed').checked=false;
      $('joint-note').value='';
      if(inlineIntentBase) {
        const restored=structuredClone(inlineIntentBase.intent);
        delete restored.model_recipe_id;
        delete restored.fit;
        restored.model_id=modelId;
        restored.conditions={...restored.conditions,joint_applicability_confirmed:false,joint_applicability_note:''};
        inlineIntentBase={...inlineIntentBase,intent:restored};
      }
    }
    S.plan=null;
    S.dirty=true;
    S.view='config';
    renderTask();renderOutput();
    await preflight();
  } finally {busy(false);}
}

function rememberEditorIntent() {
  // The model editor uses the same project. Retain the unsent configuration for this tab.
  if (!S.project) return;
  try {
    const draft = {project:S.project.id, intent:intent(), families:selectedFamilies()};
    sessionStorage.setItem('webxas-editor-return', JSON.stringify(draft));
  } catch {
    // A partially filled form can still open the editor.
    sessionStorage.removeItem('webxas-editor-return');
  }
}

function restoreEditorReturn(query) {
  if (query.get('edit') !== 'model' || query.get('project') !== S.project?.id) return;
  let draft;
  try {
    draft = JSON.parse(sessionStorage.getItem('webxas-editor-return') || 'null');
    sessionStorage.removeItem('webxas-editor-return');
  } catch { /* Stored preferences are optional. */ }
  const selectedModel = query.get('model');
  const sameProject = draft?.project === S.project.id;
  const savedIntent = sameProject ? draft.intent : null;
  let restored = savedIntent;
  if (!restored && ['exafs','series'].includes($('task').value)) restored = intent();
  if (!restored || !['exafs','series'].includes(restored.task)) {
    restored = {task:'exafs', dataset_ids:[...S.selected], requested_operations:['structural_fit'], conditions:{}};
  }
  const known = new Set(S.project.datasets.map(d => d.id));
  restored.dataset_ids = restored.dataset_ids.filter(id => known.has(id));
  restored.reference_ids = (restored.reference_ids || []).filter(id => known.has(id));
  if (selectedModel && selectedModel !== restored.model_id) {
    const exists = S.project.models.some(m => m.id === selectedModel);
    restored.model_id = exists ? selectedModel : null;
    delete restored.model_recipe_id;
    restored.conditions = {...restored.conditions, joint_applicability_confirmed:false, joint_applicability_note:''};
    if (!exists) status('该模型版本已不可用，请重新选择模型。');
    inlineIntentBase = null;
  }
  if (!(restored.requested_operations || []).includes('structural_fit')) {
    restored.requested_operations = [...(restored.requested_operations || []),'structural_fit'];
  }
  // The existing result is still available. Recomputing requires an explicit run.
  S.view = 'config';
  S.dirty = true;
  if (S.workflow && S.workflow.task !== restored.task) bindWorkflow(null);
  loadWorkflowControls({intent:restored},sameProject ? draft.families : S.familyChoices);
  renderOutput();
}


function updateWorkbenchView() {
  const hasData = Boolean(S.project?.datasets.length);
  const canRead = Boolean(S.workflow);
  const stage = S.job ? 'running' : !hasData ? 'empty'
    : canRead && (S.view === 'read' || (!S.view && !S.dirty)) ? 'read' : 'config';
  document.body.dataset.stage = stage;
  updateEditorLinks();
  placeInlineDemo(stage);
  const intake = $('intake');
  const host = stage === 'empty' ? $('entry-slot') : $('configuration');
  if (intake.parentElement !== host) host.prepend(intake);
  const more = $('intake-more');
  const drop = $('dropzone');
  if (hasData && drop.parentElement !== more) more.append(drop);
  if (!hasData && drop.parentElement !== intake) intake.insertBefore(drop, $('datasets'));
  more.hidden = !hasData;
  $('next-condition').hidden = stage !== 'config' || !S.plan?.questions?.some(q => q.blocking);
  $('configure').hidden = stage !== 'read';
  $('figure-index').hidden = stage !== 'read';
  renderSessionHistory();
  updateQualityWorkspace(stage);
}

function changeWorkbenchView(view) {
  S.view = view;
  updateWorkbenchView();
  const target = view === 'read' ? $('result-title') : document.querySelector('[data-mode][aria-checked=true]') || $('project-title');
  if (target.tagName !== 'BUTTON') target.tabIndex = -1;
  target.focus({preventScroll:true});
  window.scrollTo({top:0,behavior:'instant'});
}

function updateFigureIndex(figures,sampleCount) {
  const jump = $('figure-jump');
  const rail = $('figure-links');
  rail.replaceChildren();
  jump.replaceChildren(new Option('选择图件',''));
  for (const f of figures) {
    const id = 'result-'+f.id;
    const sample = sampleCount > 1 ? (f.display_sample_names || f.sample_names || []).join('、') : '';
    const label = [moduleTitle(f),sample].filter(Boolean).join(' · ');
    const link = document.createElement('a');
    link.href = '#'+encodeURIComponent(id);
    link.textContent = label;
    rail.append(link);
    jump.add(new Option(label,id));
  }
  $('sample-filter-label').hidden = sampleCount <= 1;
  $('jump-label').hidden = figures.length < 2;
  jump.onchange = () => {
    const card = document.getElementById(jump.value);
    if (card) {card.tabIndex=-1;card.focus();card.scrollIntoView({block:'start'});}
    jump.value='';
  };
}

function renderWorkflowIssues(workflow) {
  const missing = S.delivery?.missing || [];
  const unfinished = ['partial','needs_input'].includes(workflow.state);
  const host = $('issues');
  host.replaceChildren();
  if (!unfinished && !missing.length) return;
  const notice = document.createElement('details');
  notice.className = 'delivery-notice';
  const heading = document.createElement('summary');
  heading.textContent = missing.length ? missing.length+' 项图件未生成' : '部分分析未完成';
  notice.append(heading);
  const items = missing.map(m=>[FAMILY_NAMES[m.family] || m.family,m.reason].filter(Boolean).join(' · '));
  if (unfinished) items.push(...(workflow.issues || []).map(issue=>issue.message).filter(Boolean));
  const list = document.createElement('ul');
  for (const message of new Set(items)) {const row=document.createElement('li');row.textContent=message;list.append(row);}
  if (list.childElementCount) notice.append(list);
  const button = document.createElement('button');
  button.type='button';button.className='text-button';button.textContent='检查分析条件';
  button.onclick=()=>changeWorkbenchView('config');
  notice.append(button);host.append(notice);
}

document.addEventListener('DOMContentLoaded', () => {
  window.addEventListener('pagehide',rememberWorkbenchDraft);
  $('model-expert').addEventListener('click',event=>{
    if (event.ctrlKey || event.metaKey || event.shiftKey) rememberEditorIntent();
  });
  updateWorkbenchView();
  $('next-condition').addEventListener('click', event => {
    const resolve = $('resolve-question');
    if (resolve) { event.preventDefault(); resolve.click(); }
  });
});
