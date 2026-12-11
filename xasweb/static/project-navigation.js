'use strict';

let homeProject = null;
window.homeModeProject = () => document.body.dataset.stage === 'empty' && !S.project ? homeProject?.id : null;

function quickDestination() {
  const source = S.project || homeProject;
  if (!source?.datasets.length) return '/quick';
  const query = new URLSearchParams({project:source.id});
  let selected, references;
  if (S.project) {
    selected = [...S.selected]; references = [...S.references];
  } else {
    let draft;
    try { draft = JSON.parse(sessionStorage.getItem('webxas-draft:'+source.id) || 'null'); } catch {}
    const saved = (draft?.revision === source.revision && draft.intent) || source.metadata.automation_runs?.at(-1)?.intent || source.metadata.demo_starter?.recipe?.intent;
    selected = saved?.dataset_ids;
    references = saved?.reference_ids;
  }
  if (selected) for (const id of selected.length ? selected : ['']) query.append('sample',id);
  for (const id of references || []) query.append('reference',id);
  return '/quick?'+query;
}
function updateNavigation() {
  $('quick-mode').href = quickDestination();
  const home = document.querySelector('.session-home');
  const location = new URL('/auto?view=home',document.baseURI);
  if (S.project?.datasets.length) location.searchParams.set('resume',S.project.id);
  home.href = location.pathname+location.search;
  for (const node of document.querySelectorAll('.platform-header a[href*="view=home"]')) node.href=home.href;
}
async function showRecentProject() {
  if (new URLSearchParams(location.search).has('project')) return;
  const id=new URLSearchParams(location.search).get('resume') || localStorage.getItem('webxas-auto-project');
  if (!id) return;
  let project;
  try { project=await api('/api/pro/projects/'+encodeURIComponent(id)); } catch { return; }
  if (!project.datasets.length || S.project) return;
  homeProject=project;
  $('home-session-title').textContent=project.title;
  $('home-session-sample').textContent=project.datasets.length===1 ? project.datasets[0].filename : project.datasets.length+' 条光谱';
  $('home-continue').href='/auto?project='+encodeURIComponent(id);
  $('home-session').hidden=false;
  $('home-continue').hidden=false;
  $('home-reset').hidden=false;
  updateNavigation();
}
$('home-reset').onclick=()=>{
  homeProject=null;
  $('home-session-label').textContent='最近工程';
  $('home-session-sample').textContent='选择新光谱，或继续下方工程。';
  $('home-reset').hidden=true;
  updateNavigation();
  $('upload').focus();
};
for (const eventName of ['focus','pointerdown','click','contextmenu']) $('quick-mode').addEventListener(eventName,updateNavigation);
new MutationObserver(updateNavigation).observe(document.body,{attributes:true,attributeFilter:['data-stage']});
initialProjectReady.then(()=>{updateNavigation();return showRecentProject();}).catch(()=>{});

const modelTool=$('model-tool');
const modelFrame=$('model-frame');
function closeModelTool() {
  modelTool.close();
  modelFrame.removeAttribute('src');
  $('model-expert').focus();
}
function requestModelClose() {
  if (modelFrame.contentWindow?.hasModelDraft?.() && !window.confirm('放弃未保存的模型修改？')) return;
  closeModelTool();
}
$('model-expert').addEventListener('click',event=>{
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  if (S.busy || !S.project) return;
  const url=new URL(event.currentTarget.href);
  url.searchParams.set('embed','model');
  $('model-tool-message').hidden=true;
  modelFrame.src=url.pathname+url.search+url.hash;
  modelTool.showModal();
});
$('close-model-tool').onclick=requestModelClose;
modelTool.addEventListener('cancel',event=>{event.preventDefault();requestModelClose();});
window.addEventListener('message',async event=>{
  if (!modelTool.open || event.origin!==location.origin || event.source!==modelFrame.contentWindow ||
      event.data?.type!=='webxas:model-selected' || event.data.project!==S.project?.id) return;
  try {
    await acceptInlineModel(event.data.project,event.data.model);
    closeModelTool();
  } catch (err) {
    $('model-tool-message').textContent=err.message;
    $('model-tool-message').hidden=false;
  }
});
