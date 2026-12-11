'use strict';
const embeddedModelPanel = window.parent !== window && new URLSearchParams(location.search).get('embed')==='model';
if (embeddedModelPanel) {
  document.body.classList.add('model-panel');
  $('save-and-return').textContent='应用到当前分析';
  window.hasModelDraft = () => state.dirty;
}
function returnFromModelEditor() {
  if (!embeddedModelPanel) { location.assign($('auto-return').href); return; }
  window.parent.postMessage({type:'webxas:model-selected',project:state.project.id,model:state.model.id},location.origin);
}
