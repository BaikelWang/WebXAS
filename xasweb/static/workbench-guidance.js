'use strict';

const stateAxes = {
  temperature_K:'温度 / K', potential_V:'电位 / V', time_s:'时间 / s',
  hematite_wt_percent:'赤铁矿质量分数 / %', nominal_exposure_midpoint_s:'名义曝光中点 / s'
};

function chooseStateAxis(ids, savedKey) {
  const menu = $('state-key');
  const samples = (S.project?.datasets || []).filter(d => ids.includes(d.id));
  const usable = v => (typeof v === 'number' && Number.isFinite(v)) ||
    (typeof v === 'string' && v.trim().length > 0);
  const keys = [...new Set(samples.flatMap(d => Object.keys(d.conditions || {}).filter(k => usable(d.conditions[k]))))];
  const options = [...new Set(['temperature_K', 'potential_V', 'time_s', ...keys, ...(savedKey ? [savedKey] : [])])];
  menu.replaceChildren(new Option('请选择实际测量的状态', ''), ...options.map(k => new Option(stateAxes[k] || k, k)));
  const declared = keys.filter(k => Object.hasOwn(stateAxes,k) && samples.length >= 2 &&
    samples.every(d => usable(d.conditions[k])) && new Set(samples.map(d => d.conditions[k])).size > 1);
  menu.value = savedKey || (declared.length === 1 ? declared[0] : '');
  menu.dataset.auto = String(!savedKey);
}

function defaultFigureFamilies(task, families, operations) {
  if (task === 'plot') return families;
  const samples = (S.project?.datasets || []).filter(d => S.selected.has(d.id));
  const onlyChi = samples.length && samples.every(d => d.kind === 'chi');
  return families.filter(id => {
    if (onlyChi && ['F01','F02','F03'].includes(id)) return false;
    if (['F07','F08','F11'].includes(id)) return operations.includes('structural_fit');
    if (id === 'F09') return operations.includes('lcf');
    if (id === 'F13') return operations.includes('decomposition');
    if (task === 'series' && S.overrides.series?.near_edge_only && ['F04','F05','F06'].includes(id)) return false;
    return true;
  });
}

function modeBasis(task) {
  return {
    process:'按文件列定义读取光谱。对 μ(E) 按实测能区选择 E₀ 和归一化窗口，对 χ(k) 按覆盖范围选择傅里叶窗口。',
    xanes:'按实测能区选取 E₀ 和归一化窗口。需要估计参考组分时，选取适用的同边参考谱。',
    exafs:'复用所选模型绑定的处理快照、路径和拟合范围，检查样品、噪声与模型是否匹配。',
    series:'按真实测量状态比较样品。可直接沿用文件或工程中已声明的状态。',
    plot:'优先使用已有处理快照。外部归一化谱或 χ(k) 需要声明处理来源。'
  }[task];
}

function focusCondition(control) {
  if(!control)return;
  for(let node=control.parentElement;node;node=node.parentElement)if(node.tagName==='DETAILS')node.open=true;
  control.focus();
}

function blockerAction(q) {
  if(q.code==='detector_declaration')return ['核对复扫关系',()=>focusCondition($('detector-repeat'))];
  if(['detector_repeat_unstable','detector_repeat_scope'].includes(q.code) &&
      S.plan?.quality_assessments?.some(row=>row.dataset_id===q.dataset_id && row.evidence?.detector_repeat))
    return ['查看复扫检查',()=>openDetectorReview(q.dataset_id)];
  if(['normalization_unresolved','normalization_scope','normalization_exafs_unsupported'].includes(q.code) &&
      S.plan?.quality_assessments?.some(r=>r.dataset_id===q.dataset_id && r.evidence?.normalization_check))
    return ['查看归一化检查',()=>openNormalizationReview(q.dataset_id)];
  if(q.code==='single_edge_unresolved') return ['查看边位检查',()=>openSingleEdgeReview(q.dataset_id)];
  if(q.code==='paired_edge_conflict') return ['查看两条原谱的边位',()=>openEdgeReview(q.dataset_id)];
  if(q.code==='geometry_control') return ['核对测量对照',()=>openGeometryControls(q.dataset_id)];
  if (q.code === 'model_required' && !S.project.models.length)
    return ['打开结构模型设置', () => $('model-expert').click()];
  if (q.code === 'reference_identity') {
    const sample=S.project.datasets.find(d=>d.id===q.dataset_id);
    const references=S.project.datasets.filter(d=>S.references.has(d.id));
    const unknown=[sample,...references].find(d=>d && (!d.element || !d.edge));
    if (unknown) return ['核对 '+unknown.filename+' 的吸收边', () => showQuestion({...q,dataset_id:unknown.id,
      message:'请依据文件或测量记录填写 '+unknown.filename+' 的吸收元素与吸收边。',
      fields:q.fields.map(f=>({...f,value:f.path==='dataset.element'?unknown.element:unknown.edge}))})];
    return ['核对样品与参考谱用途', () => focusCondition(document.querySelector('[data-role]'))];
  }
  if (q.code === 'reference_required')
    return S.selected.size > 1 ? ['指定已有谱的用途', () => focusCondition(document.querySelector('[data-role]'))] :
      ['添加组分参考谱', addReferenceFiles];
  if (q.code === 'series_state_required')
    return ['选择测量状态', () => focusCondition($('state-key'))];
  if (q.code === 'preedge_windows')
    return ['填写积分与背景窗口', () => focusCondition($('pe-left'))];
  if (q.code === 'external_plot_state')
    return ['转到光谱处理', action(() => selectAnalysisMode('process'))];
  if (q.code === 'decomposition_samples')
    return ['添加样品谱', () => $('files').click()];
  if (q.code === 'xanes_requires_mu' && S.project.datasets.every(d => d.kind !== 'mu'))
    return ['添加 μ(E) 样品谱', () => $('files').click()];
  if (q.fields?.length) return ['补充必要信息', () => showQuestion(q)];
  return [];
}

function addReferenceFiles() {
  const input = document.createElement('input');
  input.type='file'; input.multiple=true; input.accept=$('files').accept;
  input.onchange=action(() => upload([...input.files], 'reference'));
  input.click();
}

function renderBlocker(q) {
  const [label, run] = blockerAction(q);
  const button = $('resolve-question');
  button.hidden = !run;
  if (run) {button.textContent=label; button.onclick=run;}
  if (q.code === 'reference_required' && S.selected.size > 1) {
    const add = document.createElement('button');
    add.type='button'; add.textContent='添加组分参考谱'; add.onclick=addReferenceFiles;
    button.after(add);
  }
}

function resolvedSettings(workflow) {
  const rows=[];
  const fixed=v => Number(v.toFixed(2)).toString();
  const span=(a,b,unit) => [a,b].every(Number.isFinite) ? fixed(a)+' ～ '+fixed(b)+' '+unit : '';
  for (const id of workflow.processing_ids) {
    const pp=S.project.processing.find(item=>item.id===id);
    const ev=pp?.metadata?.auto_evidence;
    if (!pp) continue;
    const recorded=pp.metadata?.parameter_selection;
    if(recorded?.length) {
      const name=S.project.datasets.find(d=>d.id===pp.dataset_id)?.filename || pp.dataset_id;
      rows.push([name,recorded.map(f=>f.label+' '+fixed(f.value)+(f.unit?' '+f.unit:'')+'（'+f.source+'）').join('，')]);
      continue;
    }
    if (!ev) {
      const calls=pp.resolved_calls||[];
      const name=S.project.datasets.find(d=>d.id===pp.dataset_id)?.filename || pp.dataset_id;
      for(const c of calls) rows.push([name+' · '+c.operation,JSON.stringify(c.arguments)]);
      continue;
    }
    const name=S.project.datasets.find(d=>d.id===pp.dataset_id)?.filename || pp.dataset_id;
    const p=pp.parameters;
    const values=[];
    if (ev.input_kind==='mu' && Number.isFinite(p.e0)) {
      values.push('E₀ '+fixed(p.e0)+' eV');
      const pre=span(p.pre1,p.pre2,'eV'), post=span(p.norm1,p.norm2,'eV');
      if (pre && post) values.push('相对 E₀ 的前边窗 '+pre+'，后边窗 '+post);
      if (Array.isArray(ev.measured_energy_range_eV))
        values.push('实测能区 '+span(...ev.measured_energy_range_eV,'eV'));
    }
    if (!pp.metadata.normalization_only && pp.arrays.chir_mag && Number.isFinite(p.kmax)) {
      values.push('傅里叶 k 窗 '+span(p.kmin,p.kmax,'Å⁻¹'));
      if (ev.input_kind==='mu' && Number.isFinite(p.rbkg)) values.push('R_bkg '+fixed(p.rbkg)+' Å');
    }
    if (values.length) rows.push([name,values.join('；')]);
  }
  return rows.length ? '<h3>逐谱处理参数</h3>'+table(rows) : '';
}

let settingsTimer;
function watchScientificSettings() {
  const ids=new Set(['references-confirmed','reference-note','joint-confirmed','joint-note',
    'independent-repeats','repeats-note','merge-repeats','calibration-energy','calibration-confirmed',
    'calibration-note','pe-left','pe-peak','pe-right','lcf-ordinate','decomp-window','decomp-count']);
  $('settings-dialog').addEventListener('input',event=>{
    const field=event.target;
    if (S.busy || !S.project || (!ids.has(field.id) && !field.hasAttribute('data-cal-target'))) return;
    const pid=S.project.id, mode=$('task').value;
    S.checkToken++; S.plan=null; S.dirty=true; $('analyze').disabled=true;
    $('plan-summary').textContent='正在检查数据与适用条件…';
    clearTimeout(settingsTimer);
    const token=S.checkToken;
    settingsTimer=setTimeout(async()=>{
      if (pid!==S.project?.id || mode!==$('task').value || token!==S.checkToken) return;
      try {await preflight();}
      catch(e) {if (pid===S.project?.id && mode===$('task').value) $('plan-summary').textContent=e.message;}
    },250);
  });
}
