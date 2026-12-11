'use strict';

let detectorPairs={project:null,values:{}};
function restoreDetectorPairs(value) {
  detectorPairs={project:S.project?.id,values:structuredClone(value||{})};
}

function selectedDetectorPairs() {
  if(detectorPairs.project!==S.project?.id)restoreDetectorPairs({});
  return Object.fromEntries(Object.entries(detectorPairs.values).filter(([id])=>S.selected.has(id)));
}

function detectorSelect(node, items, label, desired) {
  node.replaceChildren(new Option(label,''),...items.map(d=>new Option(d.filename,d.id)));
  node.value=desired;
  if(!node.value)node.selectedIndex=0;
}

function renderDetectorControls() {
  const pane=$('detector-panel'), project=S.project;
  const hadSameProject=detectorPairs.project===project?.id;
  selectedDetectorPairs();
  const spectra=(project?.datasets||[]).filter(d=>d.kind==='mu');
  const samples=spectra.filter(d=>S.selected.has(d.id));
  pane.hidden=$('task').value==='plot'||!samples.length;
  if(pane.hidden)return;
  const target=$('detector-target');
  detectorSelect(target,samples,'选择目标谱',hadSameProject?target.value:'');
  if(!target.value)target.value=samples[0].id;
  const binding=detectorPairs.values[target.value]||{};
  detectorSelect($('detector-repeat'),spectra.filter(d=>d.id!==target.value),'选择复扫',binding.repeat_dataset_id||'');
  detectorSelect($('detector-array'),spectra.filter(d=>d.id!==target.value && d.id!==binding.repeat_dataset_id),
    '不使用阵列',binding.array_dataset_id||'');
  const fields={'detector-id':'detector_id','detector-scan':'target_scan_id','detector-repeat-scan':'repeat_scan_id',
                'detector-unit':'signal_unit','detector-note':'note','detector-relation':'array_relationship'};
  for(const [field,key] of Object.entries(fields))$(field).value=binding[key]||'';
  $('detector-state').checked=binding.same_state_confirmed===true;
  $('detector-units').checked=binding.comparable_units===true;
  const gain=binding.gain_record||{};
  for(const key of ['stage','original','repeat','unit','source','correction'])$('detector-gain-'+key).value=gain[key]??'';
  $('detector-gain-corrected').checked=gain.already_corrected===true;
  if(gain.stage)$('detector-gain-record').open=true;
  syncDetectorFields();
}

function syncDetectorFields() {
  $('detector-form').hidden=!$('detector-repeat').value;
  $('detector-unit-row').hidden=!$('detector-units').checked;
  $('detector-relation-row').hidden=!$('detector-array').value;
  $('detector-gain-fields').hidden=!$('detector-gain-stage').value;
  $('detector-gain-correction-row').hidden=!$('detector-gain-corrected').checked;
}

function bindDetectorControls() {
  $('detector-target').onchange=renderDetectorControls;
  for(const key of ['detector-repeat','detector-array','detector-units','detector-gain-stage','detector-gain-corrected'])$(key).onchange=syncDetectorFields;
  $('detector-import').onclick=()=>$('detector-file').click();
  $('detector-file').onchange=action(async()=>{
    const field=$('detector-file'), file=field.files[0];field.value='';
    if(file)await upload([file],'geometry');
    renderDetectorControls();
  });
  async function change(binding) {
    const target=$('detector-target').value;
    if(!target)return;
    if(binding)detectorPairs.values[target]=binding;
    else delete detectorPairs.values[target];
    renderDetectorControls();S.plan=null;S.dirty=true;await preflight();
  }
  $('detector-remove').onclick=action(async()=>change(null));
  $('detector-apply').onclick=action(async()=>{
    const entry={repeat_dataset_id:$('detector-repeat').value,
      detector_id:$('detector-id').value.trim(),target_scan_id:$('detector-scan').value.trim(),
      repeat_scan_id:$('detector-repeat-scan').value.trim(),same_state_confirmed:$('detector-state').checked,
      comparable_units:$('detector-units').checked,signal_unit:$('detector-unit').value.trim(),note:$('detector-note').value.trim()};
    if($('detector-array').value){
      entry.array_dataset_id=$('detector-array').value;entry.array_relationship=$('detector-relation').value;
    }
    const gainStage=$('detector-gain-stage').value;
    if(gainStage){
      entry.gain_record={stage:gainStage,original:$('detector-gain-original').valueAsNumber,
        repeat:$('detector-gain-repeat').valueAsNumber,unit:$('detector-gain-unit').value.trim(),
        source:$('detector-gain-source').value.trim(),already_corrected:$('detector-gain-corrected').checked,
        correction:$('detector-gain-correction').value.trim()};
    }
    await change(entry);
  });
}

function detectorButton(id,run=null) {
  const button=document.createElement('button');button.type='button';button.className='quiet';button.textContent='查看复扫检查';
  button.onclick=()=>openDetectorReview(id,run);
  return button;
}

function openDetectorReview(id,run=null) {
  const record=run||S.plan;
  const report=record?.quality_assessments?.find(q=>q.dataset_id===id && q.scope==='near_edge')?.evidence?.detector_repeat;
  if(!report)return;
  $('detector-review-summary').textContent=report.summary;
  const rows=$('detector-review-values');rows.replaceChildren();
  function value(label,text) {
    if(text===null || text===undefined)return;
    const dt=document.createElement('dt'),dd=document.createElement('dd');
    dt.textContent=label;dd.textContent=text;rows.append(dt,dd);
  }
  function number(v,unit='') {return Number.isFinite(v)?Number(v.toPrecision(5))+unit:null;}
  value('探测元件',report.binding.detector_id);
  value('原扫描 / 复扫',report.binding.target_scan_id+' / '+report.binding.repeat_scan_id);
  value('原扫描 E₀',number(report.target?.e0_eV,' eV'));
  value('复扫 E₀',number(report.repeat?.e0_eV,' eV'));
  if(report.array_comparison?.reference_acquisitions===1)
    value('阵列对照','来自一次采集，待独立复核');
  const gain=report.gain_record;
  if(gain){
    value(gain.stage==='detector'?'探测元件设置':'入射监测 I₀ 设置',gain.original+' / '+gain.repeat+' '+gain.unit);
    value('增益记录出处',gain.source);
    if(gain.changed && !gain.already_corrected)value('原尺度','设置不同，待核对');
    if(gain.already_corrected)value('输入校正依据',gain.correction);
  }
  const comparison=report.repeat_comparison||{};
  value('两次边位差',number(comparison.edge_gap_eV??comparison.e0_delta_eV??(Number.isFinite(report.target?.e0_eV) && Number.isFinite(report.repeat?.e0_eV)?Math.abs(report.target.e0_eV-report.repeat.e0_eV):null),' eV'));
  value('原尺度阶跃比（复扫／原扫）',number(comparison.raw_gain_ratio));
  value('谱形 RMS 差',number(comparison.shape_binned_rms));
  $('detector-review-save').onclick=()=>{
    const saved={project_id:record.project_id||S.project.id,workflow_id:run?.id||null,report};
    downloadResponse(new Response(new Blob([JSON.stringify(saved,null,2)],{type:'application/json'})),
      'WebXAS-detector-repeat-'+id+'.json');
  };
  openDialog('detector-review');
}
