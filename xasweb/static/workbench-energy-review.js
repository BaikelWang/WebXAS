'use strict';

function measuredEnergy(value) {
  return Number.isFinite(value) ? value.toFixed(2) : '—';
}

function openEdgeReview(datasetId, workflow=null) {
  const plan=workflow||S.plan;
  const row=plan?.quality_assessments?.find(item=>item.dataset_id===datasetId && item.evidence?.reason==='paired_edge_conflict');
  if(!row){status('数据已更新，请重新预检。');return;}
  const g=row.evidence.geometry_comparison;
  const items=[
    ['样品',g.sample_dataset_id,g.sample_e0_eV,g.sample_source_sha256],
    ['对照',g.reference_dataset_id,g.reference_e0_eV,g.reference_source_sha256]
  ];
  const label=id=>S.project.datasets.find(d=>d.id===id)?.filename||id;
  $('edge-review-summary').textContent=g.summary||'原谱边位需要复核。';
  const table=$('edge-review-body');
  table.replaceChildren();
  for(const [role,id,energy] of items) {
    const tr=table.insertRow();
    tr.insertCell().textContent=role;
    tr.insertCell().textContent=label(id);
    tr.insertCell().textContent=measuredEnergy(energy);
    const cell=tr.insertCell();
    if(workflow){cell.textContent='运行快照';continue;}
    const edit=document.createElement('button');
    edit.type='button';edit.className='text-button';edit.textContent='核对列';
    edit.setAttribute('aria-label','核对'+role+'的列定义');
    edit.onclick=()=>{closeDialog('edge-review-dialog');$('edit-dataset').value=id;renderMetadata();openDialog('metadata-dialog');};
    cell.append(edit);
  }
  $('save-edge-review').onclick=()=>{
    const header=['role','dataset_id','raw_sha256','raw_estimated_e0_eV','sample_minus_reference_eV',
      'edge_tolerance_eV','edge_check','requested_origin_native_eV','status','project_id','project_revision','plan_fingerprint','workflow_id'];
    const rows=items.map(([,id,e,sha],i)=>[i?'reference':'sample',id,sha,e,g.edge_difference_eV,
      g.edge_tolerance_eV,g.edge_check,g.requested_origin_native_eV,'paired_edge_conflict',plan.project_id||S.project.id,plan.revision??plan.input_revision,
      plan.plan_fingerprint??plan.provenance?.plan_fingerprint,workflow?.id]);
    const field=v=>{
      if(typeof v==='number')return String(v);
      const t=String(v??'');
      return '"'+(/^[=+\-@\t\r]/.test(t)?"'":'')+t.replaceAll('"','""')+'"';
    };
    const csv='\uFEFF'+[header,...rows].map(r=>r.map(field).join(',')).join('\r\n')+'\r\n';
    downloadResponse(new Response(new Blob([csv],{type:'text/csv;charset=utf-8'})),
      'WebXAS-edge-review-'+datasetId+'-'+(workflow?.id||plan.plan_fingerprint).slice(0,12)+'.csv');
  };
  openDialog('edge-review-dialog');
}

const axisBases={as_recorded:'仪器原始能轴',author_calibrated:'作者已校准',simultaneous_reference:'同次参比校准'};
const axisFields={scale:'axis-scale',scale_id:'axis-scale-id',reference_material:'axis-standard',anchor_eV:'axis-anchor',applied_shift_eV:'axis-shift',source:'axis-source',note:'axis-note'};

function readAxisEditor(d) {
  const record=d.metadata?.energy_axis_record || {};
  const editor=$('axis-record-editor');
  editor.dataset.edited='0';
  $('axis-basis').value=record.basis||'';
  for(const [key,id] of Object.entries(axisFields))$(id).value=record[key]??'';
  $('axis-record-fields').hidden=!$('axis-basis').value;
  editor.oninput=()=>{editor.dataset.edited='1';$('axis-record-fields').hidden=!$('axis-basis').value;};
}

function writeAxisEditor(d) {
  if($('axis-record-editor').dataset.edited!=='1')return;
  const basis=$('axis-basis').value;
  if(!basis){delete d.metadata.energy_axis_record;return;}
  const row={...d.metadata.energy_axis_record,basis};
  for(const [key,id] of Object.entries(axisFields)) {
    const field=$(id), value=field.value.trim();
    if(!field.validity.valid)throw Error('请核对能标记录的数值。');
    if(!value)delete row[key];
    else row[key]=field.type==='number' ? field.valueAsNumber : value;
  }
  d.metadata.energy_axis_record=row;
}

function axisSources(run, sampleId, evidence) {
  const snapshot=run.provenance?.input_energy_axes||{};
  const relevant=[sampleId,...(evidence.reference_ids||[])].filter(id=>snapshot[id]);
  if(!relevant.length)return '';
  const rows=relevant.map(id=>{
    const a=snapshot[id], scale={absolute:'绝对能标',relative:'相对能标'}[a.scale], ref=[a.reference_material, Number.isFinite(a.anchor_eV)?a.anchor_eV+' eV':''].filter(Boolean).join(' · ');
    const shift=Number.isFinite(a.applied_shift_eV)?' · 文件已平移 '+a.applied_shift_eV+' eV':'';
    return '<li><strong>'+esc(a.filename||id)+'</strong> · '+esc(axisBases[a.basis]||a.basis)+(scale?' · '+scale:'')+
      (ref?' · '+esc(ref):'')+esc(shift)+(a.source?'<br>'+esc(a.source):'')+'</li>';
  }).join('');
  return '<details class="landmark-details"><summary>核对输入能标来源</summary><ul>'+rows+'</ul>'+
    '<small>记录来自本次运行的输入声明；所列文件平移量不会在分析中再次施加。</small></details>';
}

function landmarkTable(e, sampleId, name) {
  const features=e.measured_landmarks;
  if(!features?.sample || !features.references)return '';
  const states={resolved:'可比较',insufficient_coverage:'覆盖不足',insufficient_sampling:'采样不足',
    unresolved_peak:'峰形未分辨',unresolved_extremum:'极值未分辨'};
  const entries=[['样品',sampleId,features.sample],...Object.entries(features.references).map(([id,value])=>
    [id===e.target_reference_id?'目标参比':'竞争参比',id,value])];
  const rows=entries.map(([role,id,value])=>{
    const cells=['white_line_eV','rise_2eV_secant_eV','rise_4eV_secant_eV'].map(k=>
      '<td>'+(value.status==='resolved'?measuredEnergy(value[k]):'—')+'</td>').join('');
    return '<tr><th scope="row">'+esc(role)+'<small>'+esc(name(id))+'</small></th>'+cells+
      '<td>'+esc(states[value.status]||'待核对')+'</td></tr>';
  }).join('');
  return '<details class="landmark-details"><summary>比较样品与两种参比的近边特征</summary><div class="table-wrap">'+
    '<table><thead><tr><th>来源</th><th>白线<br>eV</th><th>上升沿<br>2 eV 跨度</th><th>上升沿<br>4 eV 跨度</th><th>特征</th></tr></thead>'+
    '<tbody>'+rows+'</tbody></table></div><small>白线和上升沿的位置均以 eV 计。上升沿用两种跨度的吸收增量最大处定位。</small></details>';
}
