'use strict';

// The split control lives beside the user's input. The same control is also
// available when reopening a completed project, where the intake panel is hidden.
const inlineDemoDefaults = {process:'repeat-merge', xanes:'lcf', exafs:'znse', series:'series', plot:'wavelet'};
const inlineDemoLabels = {
  znse:'ZnSe · 结构拟合', lcf:'Fe · 组分拟合', difference:'Fe · 差谱',
  preedge:'Fe · 预边积分', wavelet:'Cu · 小波绘图', series:'Fe · 状态热图',
  joint:'Cu · 双温联合拟合', decomposition:'Fe · PCA / MCR', 'repeat-merge':'Fe · 重复扫描合并'
};
let inlineIntentBase = null;
let preferredExample = inlineDemoDefaults.process;

function suggestInlineDemo(mode) {
  preferredExample = inlineDemoDefaults[mode] || 'znse';
  const menu = document.getElementById('demo-choice');
  if (Array.from(menu.options).some(option => option.value === preferredExample)) menu.value = preferredExample;
}

function placeInlineDemo(stage) {
  const tools = $('demo-tools');
  const slot = $(stage === 'empty' ? 'starter-slot' : stage === 'read' ? 'project-demo-slot' : 'intake-demo-slot');
  if (tools.parentElement !== slot) slot.append(tools);
  const start = $('analyze');
  const firstRun = stage === 'config';
  if (firstRun && start.parentElement !== $('demo-run-slot')) $('demo-run-slot').append(start);
  if (!firstRun && start.parentElement !== $('input-panel')) $('input-panel').insertBefore(start,$('review-settings'));
}

function applyInlineRecipe(project) {
  const entry = project.metadata.demo_starter;
  const recipe = entry.recipe;
  S.familyChoices = recipe.figure_families.slice();
  loadWorkflowControls({intent:recipe.intent}, recipe.figure_families);
  applyStyle(recipe.style);
  S.dirty = true;
  S.view = 'config';
  preferredExample = entry.id;
  if (Array.from($('demo-choice').options).some(o=>o.value === entry.id)) $('demo-choice').value = entry.id;
  // Native controls display several defaults even when an archived intent leaves them implicit.
  inlineIntentBase = {projectId:project.id, controls:intentFromControls(), intent:recipe.intent};
}

function inlineIntent(controls) {
  const baseline = inlineIntentBase;
  if (!baseline || baseline.projectId !== S.project?.id || controls.task !== baseline.intent.task) return controls;
  // Keep the verified recipe for untouched fields; each user-edited field
  // follows exactly the same form logic as a normal project.
  const out = structuredClone(baseline.intent);
  const keys = new Set([...Object.keys(baseline.controls),...Object.keys(controls)]);
  for (const key of keys) {
    if (JSON.stringify(controls[key]) === JSON.stringify(baseline.controls[key])) continue;
    if (key in controls) out[key] = structuredClone(controls[key]);
    else delete out[key];
  }
  return out;
}

function inlinePair(workflow, spectra) {
  const recipe = S.project?.metadata.demo_starter?.recipe;
  if (!recipe?.difference_datasets?.length || !workflow || workflow.task !== recipe.intent.task ||
      inlineIntentBase?.projectId !== S.project.id || inlineIntentBase.intent.task !== recipe.intent.task) return null;
  const pair = recipe.difference_datasets.map(id=>spectra.find(pp=>pp.dataset_id === id)?.id);
  return pair.every(Boolean) ? pair : null;
}

async function loadInlineDemo() {
  const selected = $('demo-choice').value;
  if (!selected) return;
  const payload = await api('/api/demos/'+encodeURIComponent(selected)+'/load', json({}));
  const previous = S.project?.id;
  S.workflow=null; S.delivery=null; S.plan=null; S.checkToken++; S.figures=[]; S.question=null;
  S.references.clear(); S.selected.clear(); S.standards.clear(); S.operations=[]; S.familyChoices=null;
  S.overrides={}; inlineIntentBase=null;
  $('raw-preview').hidden=true;
  for (const id of ['figure-list','figure-links','issues','data-summary','method-summary','record','missing']) $(id).replaceChildren();
  $('output-change').hidden=true;
  if (previous && previous !== payload.project.id) history.pushState(null,'','/auto?project='+encodeURIComponent(payload.project.id));
  setProject(payload.project,true);
  tab('figures');
  await preflight();
  status(S.plan?.questions?.some(q=>q.blocking)?'示例已载入，请补充所示条件。':'示例已载入，可以开始分析。');
  window.scrollTo({top:0,behavior:'instant'});
  if (!$('analyze').disabled) $('analyze').focus({preventScroll:true});
}

async function enableInlineDemos(ready) {
  const [data] = await Promise.all([api('/api/demo-starters'),ready]);
  if (!data.cases.length) return;
  const select=$('demo-choice');
  for (const row of data.cases) select.add(new Option(inlineDemoLabels[row.id] || row.title, row.id));
  select.value = Array.from(select.options).some(o=>o.value===preferredExample) ? preferredExample : select.options[0].value;
  select.onchange = () => { preferredExample=select.value; };
  $('load-demo').onclick=action(loadInlineDemo);
  $('demo-tools').hidden=false;
  $('starter-shelf').hidden=false;
  placeInlineDemo(document.body.dataset.stage);
}
