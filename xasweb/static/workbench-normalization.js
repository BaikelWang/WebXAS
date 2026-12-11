'use strict';

function normalizationButton(datasetId, run=null) {
  const button=document.createElement('button');
  button.type='button';button.className='quiet';button.textContent='查看归一化检查';
  button.onclick=()=>openNormalizationReview(datasetId,run);
  return button;
}

function openNormalizationReview(id, run=null) {
  const record=run || S.plan;
  const row=record?.quality_assessments?.find(item=>item.dataset_id===id &&
    item.scope==='near_edge' && item.evidence?.normalization_check);
  if(!row){status('请查看该次处理保存的归一化记录。');return;}
  const check=row.evidence.normalization_check;
  $('norm-review-title').textContent=({local_only:'局部近边归一化',descriptive_only:'可读近边 · 保留原信号'})[check.status] || '归一化阶跃待核对';
  $('norm-review-summary').textContent=check.summary;
  const dl=$('norm-review-values');dl.replaceChildren();
  function value(name,text){
    const dt=document.createElement('dt'), dd=document.createElement('dd');
    dt.textContent=name;dd.textContent=text;dl.append(dt,dd);
  }
  if(Number.isFinite(check.e0_eV))value('已定位的 E₀',check.e0_eV.toFixed(2)+' eV');
  const fits=[[check.default_fit,'默认后边窗（供核对）']];
  if(check.status==='local_only')fits.push([check.selected_fit,'采用的局部窗']);
  else if(check.manual_fields?.length)fits.push([check.selected_fit,'手动窗口']);
  for(const [fit,name] of fits){
    if(!fit || !Number.isFinite(fit.signed_step))continue;
    value(name,'E₀ + ['+Number(fit.norm1.toFixed(2))+', '+Number(fit.norm2.toFixed(2))+'] eV');
    value('拟合阶跃',Number(fit.signed_step.toPrecision(5)).toString());
  }
  if(check.status==='descriptive_only'){
    const bands=(check.native_noise_bands||[]).filter(b=>Number.isFinite(b.fraction_of_step));
    if(bands.length)value('窗口内散布 / 阶跃',bands.map(b=>Math.round(100*b.fraction_of_step)+'%').join('、'));
    value('输出单位','原信号单位，仅扣除预边背景');
  }
  if(check.interpretation_range_eV?.length===2)value('近边解读能区',check.interpretation_range_eV.map(x=>x.toFixed(2)).join(' – ')+' eV');
  if(check.output_range_eV?.length===2)value('快照保留能区',check.output_range_eV.map(x=>x.toFixed(2)).join(' – ')+' eV');
  $('norm-review-save').onclick=()=>{
    const payload={project_id:record.project_id||S.project.id,workflow_id:run?.id||null,
      plan_fingerprint:record.plan_fingerprint||record.provenance?.plan_fingerprint||null,assessment:row};
    downloadResponse(new Response(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'})),
      'WebXAS-normalization-'+id+'-'+(run?.id||record.plan_fingerprint||'preflight').slice(0,12)+'.json');
  };
  openDialog('norm-review');
}
