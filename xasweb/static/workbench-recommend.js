'use strict';
window.WebXASRecommendations = (() => {
  let generation = 0;
  let disabledFor = '';
  const selectionKey = () => [S.project?.id,...[...S.selected].sort()].join('|');
  document.addEventListener('change',e=>{
    if(e.target.dataset.operation==='lcf')disabledFor=e.target.checked?'':selectionKey();
  },true);
  const host = () => document.getElementById('guided-recommendations');
  const hint = message => '<p class="hint">'+esc(message)+'</p>';
  const button = (id,label) => '<button type="button" id="'+id+'" class="quiet">'+esc(label)+'</button>';
  function clear() {
    generation++;
    if (host()) {host().hidden=true; host().replaceChildren();}
  }
  function request(reviewAgain=false) {
    return {expected_revision:S.project.revision,intent:intent(),role_reference_ids:[...S.references],review_again:reviewAgain};
  }
  function openDetails(id) {
    const panel = $(id);
    panel.hidden=false;
    for(let node=panel;node;node=node.parentElement) if(node.tagName==='DETAILS')node.open=true;
    panel.scrollIntoView({block:'nearest'});
    panel.querySelector('input,select')?.focus({preventScroll:true});
  }
  function processCard(data) {
    const groups = data.groups||[];
    const info=groups.map(g=>esc(g.sample_id)+' · '+esc(g.labels.join('、'))+
        (g.duplicate?'（含相同原始字节，不能作为独立重复）':'')).join('<br>');
    host().innerHTML='<h3>重复扫描与能标</h3>'+(info?'<p>'+info+'</p>':
      hint('如有重复扫描，请在数据条件中登记样品 ID 和测量状态。'))+
      button('guided-repeats','查看重复扫描分组与合并')+' '+button('guided-standard','指定校准标准与适用扫描');
    $('guided-repeats').onclick=()=>openDetails('repeat-panel');
    $('guided-standard').onclick=()=>openDetails('calibration-panel');
  }
  function lineFor(row,task) {
    if(task==='exafs'){
      const windows=row.bindings.map(b=>{
        const t=b.transform;
        return b.dataset_id+' · k '+t.kmin+'–'+t.kmax+' Å⁻¹，R '+t.rmin+'–'+t.rmax+' Å，k 权重 '+t.kweight+
          '，路径 '+b.paths.map(p=>p.id+' ('+p.reff_A.toFixed(3)+' Å)').join('、');
      }).join('；');
      return [windows,'独立点估计 '+row.n_independent.toFixed(1)+'，自由参数 '+row.n_parameters,
        row.s02_eligible.length?'具备条件的 S₀² 校准 '+row.s02_eligible.join('、')+'，实际绑定以拟合记录为准。':
        '无适用的 S₀² 校准，振幅与配位数解释受限。',row.notes].filter(Boolean).join('。');
    }
    const src=row.source;
    return [row.owned?'工程参考':'公共谱库',src.phase,src.facility,src.mode,src.license,
      src.source_record_id||src.project_dataset_id,'筛选 RMS '+row.rmse.toPrecision(3)].filter(Boolean).join(' · ');
  }
  function optionsCard(data,plan) {
    const task=data.task, exafs=task==='exafs', candidates=data.candidates||[];
    const explanation=exafs?'仅列出已绑定到本次样品、通过路径、噪声和信息量检查的模型。':
      '按同元素、同吸收边的公共实测能区筛选。谱形距离用于排序，端元身份与可转移性由测量依据确定。';
    let html='<h3>'+(exafs?'候选结构模型':'候选参考谱')+'</h3>'+hint(explanation);
    if(!candidates.length){
      html+=hint(exafs?'当前无可用模型。可在模型设置中提供结构和 FEFF 路径，或先做基础处理。':
        '未找到符合范围和身份要求的端元。可上传已知参考谱，指定用途为“组分参考”。');
    } else {
      if(!exafs)html+=hint('初始拟合窗 '+data.window_eV.join('–')+' eV。端元不完整时保留开放系数和。');
      html+=candidates.map((r,n)=>{
        const checked=exafs?(r.key===$('model').value || candidates.length===1):r.selected;
        const src=r.source?.source_url;
        const link=typeof src==='string'&&/^https?:\/\//i.test(src)?' <a target="_blank" rel="noopener noreferrer" href="'+esc(src)+'">来源</a>':'';
        return '<label class="check"><input type="'+(exafs?'radio':'checkbox')+'" name="guided-choice" value="'+n+'" '+(checked?'checked':'')+'><span>'+esc(r.label)+link+'<small style="display:block">'+esc(lineFor(r,task))+'</small></span></label>';
      }).join('');
      if(!exafs)html+='<label class="check"><input id="guided-closure" type="checkbox" '+(intent().lcf?.sum_to_one===true?'checked':'')+'>确认所选端元足以覆盖样品，约束系数和为 1</label>';
      if(!exafs)html+='<p id="guided-correlated" class="hint" aria-live="polite"></p>';
      html+='<label>适用依据<input id="guided-note" maxlength="1500" placeholder="'+
        (exafs?'结构来源、路径与样品依据；多谱模型请说明共享关系':'端元身份、归一化与测量条件')+'"></label>'+
        button('guided-confirm',exafs?'确认模型并保存依据':'确认参考与约束并保存依据');
    }
    if(data.rejected?.length)html+='<details><summary>未入选候选（'+data.rejected.length+'）</summary>'+
      data.rejected.slice(0,12).map(r=>hint(r.key+' · '+r.reason)).join('')+'</details>';
    host().innerHTML=html;
    if($('guided-correlated')){
      const update=()=>{
        const keys=new Set([...host().querySelectorAll('[name="guided-choice"]:checked')].map(el=>candidates[Number(el.value)].key));
        const pairs=(data.pair_checks||[]).filter(p=>p.keys.every(k=>keys.has(k)));
        $('guided-correlated').textContent=pairs.length?'所选端元中 '+pairs.length+' 对高度相关或变化不足，单独系数可能不唯一。':'';
      };
      host().querySelectorAll('[name="guided-choice"]').forEach(el=>el.addEventListener('change',update));update();
    }
    if($('guided-confirm'))$('guided-confirm').onclick=action(async()=>{
      const req=request();
      const keys=[...host().querySelectorAll('[name="guided-choice"]:checked')].map(el=>candidates[Number(el.value)].key);
      if(!keys.length || keys.length>8)throw Error('请选择 1 至 8 个候选。');
      if(!exafs&&!operationSelection().includes('lcf')&&operationSelection().length>=2)throw Error('本次最多运行两项分析，请先取消一项再启用 LCF。');
      const note=$('guided-note').value.trim();
      if(!note)throw Error('请填写适用依据后确认。');
      const fingerprints=Object.fromEntries(candidates.filter(c=>keys.includes(c.key)).map(c=>[c.key,c.fingerprint]));
      const result=await api(auto('/recommendations/confirm'),json({...req,keys,note,fingerprints,confirmed:true,sum_to_one:!exafs&&$('guided-closure').checked}));
      setProject(await api(pro('')));
      await apply(result.saved,req.intent);
    });
  }
  function applied(rec,current) {
    const p=rec.patch;
    if(rec.task==='exafs')return current.model_id===p.model_id &&
      Object.entries(p.conditions).every(([k,v])=>current.conditions?.[k]===v);
    return (current.requested_operations||[]).includes('lcf') &&
      JSON.stringify(current.reference_ids)===JSON.stringify(p.reference_ids) &&
      Object.entries(p.lcf).every(([k,v])=>JSON.stringify(current.lcf?.[k])===JSON.stringify(v)) &&
      Object.entries(p.conditions).every(([k,v])=>current.conditions?.[k]===v);
  }
  async function apply(rec, cur=intent()) {
    const value=structuredClone(cur);
    const ops=new Set(value.requested_operations||[]);
    ops.add(rec.task==='xanes'?'lcf':'structural_fit');
    if(ops.size>2)return;
    const conditions={...value.conditions,...rec.patch.conditions};
    Object.assign(value,structuredClone(rec.patch),{requested_operations:[...ops],conditions});
    loadWorkflowControls({intent:value},S.familyChoices);
    S.dirty=true;
    await preflight();
  }
  async function render(plan,reviewAgain=false) {
    if(!host() || !S.project || !S.selected.size) return;
    const ticket=++generation, req=request(reviewAgain);
    if(!['process','xanes','exafs'].includes(req.intent.task))return;
    const id=S.project.id;
    try {
      const result=await api(auto('/recommendations'),json(req));
      if(ticket!==generation || id!==S.project?.id || S.project.revision!==req.expected_revision || S.plan!==plan)return;
      host().hidden=false;
      if(result.task==='process'){processCard(result);return;}
      if(result.configured){host().hidden=true;return;}
      if(result.saved){
        const r=result.saved;
        const warning=r.evidence?.correlated_pairs?.length?' · 端元高度相关，系数可能不唯一。':'';
        const label=r.task==='xanes'?'参考谱与约束':'结构模型';
        host().innerHTML='<h3>已确认'+label+'</h3>'+hint(r.note+warning)+button('guided-change','重新选择候选');
        $('guided-change').onclick=()=>render(plan,true);
        if(!applied(r,req.intent) && !(r.task==='xanes' && disabledFor===selectionKey()))await apply(r,req.intent);
        return;
      }
      optionsCard(result,plan);
    } catch(e) {
      if(ticket!==generation||id!==S.project?.id)return;
      host().hidden=false;host().innerHTML=hint(e.message);
    }
  }
  return {render,clear};
})();
