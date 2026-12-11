'use strict';
bindGeometryControls();
bindDetectorControls();

$('home-import').onclick=()=>$('project-file').click();
$('project-menu').addEventListener('click',renderProjectCatalog);
$('same-mode').onclick=()=>{
  document.body.classList.toggle('show-goals');
  const expanded=document.body.classList.contains('show-goals');
  $('same-mode').setAttribute('aria-expanded',String(expanded));
  if(expanded)document.querySelector('[data-mode][aria-checked=true]')?.focus();
};
$('target-reference').onchange=action(async()=>{S.plan=null;S.dirty=true;await preflight();});
$('configuration').addEventListener('input',event=>{
  if(document.body.dataset.stage==='config' && event.target.matches('select,input,textarea'))$('saved-indicator').textContent='工程已保存 · 正在编辑设置';
});
