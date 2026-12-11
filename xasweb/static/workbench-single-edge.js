'use strict';

function rawEdgeFigure(measuredPoints) {
  const rows=(measuredPoints||[]).filter(p=>Array.isArray(p) && p.length===2 && p.every(Number.isFinite));
  if(rows.length<2)return '';
  const xMin=Math.min(...rows.map(p=>p[0])), xMax=Math.max(...rows.map(p=>p[0]));
  const yMin=Math.min(...rows.map(p=>p[1])), yMax=Math.max(...rows.map(p=>p[1]));
  if(xMax<=xMin)return '';
  const x=v=>46+352*(v-xMin)/(xMax-xMin), y=v=>87-64*(v-yMin)/(yMax-yMin||1);
  const dots=rows.map(([e,mu])=>'<circle cx="'+x(e).toFixed(2)+'" cy="'+y(mu).toFixed(2)+'" r="1.65"/>').join('');
  const label=v=>esc(String(Number(v.toPrecision(5))));
  return '<figure class="single-edge-raw"><svg viewBox="0 0 428 124" role="img" aria-label="原始吸收信号的实测点">'+
    '<path d="M45 15 V91 H399" fill="none" stroke="#74857f"/><g fill="#24665d">'+dots+'</g>'+
    '<text x="43" y="25" text-anchor="end">'+label(yMax)+'</text><text x="43" y="89" text-anchor="end">'+label(yMin)+'</text>'+
    '<text x="46" y="109">'+label(xMin)+'</text><text x="398" y="109" text-anchor="end">'+label(xMax)+'</text>'+
    '<text x="217" y="115" text-anchor="middle">Energy (eV)</text></svg><figcaption>原始近边测点 · 原文件能量轴</figcaption></figure>';
}

function openSingleEdgeReview(id, workflow=null) {
  const record=workflow || S.plan;
  const row=record?.quality_assessments?.find(r=>r.dataset_id===id && r.scope==='near_edge' && r.evidence?.reason==='single_edge_unresolved');
  if(!row){status('光谱或设置已更新，请重新检查。');return;}
  const proof=row.evidence, check=proof.single_edge_check;
  $('single-edge-summary').textContent=check?.summary||row.summary;
  $('single-edge-raw').innerHTML=rawEdgeFigure(check?.raw_near_edge_points);
  const alternate=$('single-edge-alternate');alternate.hidden=!check?.alternate_transition;
  alternate.textContent=check?.alternate_transition?.summary || '';
  const list=$('single-edge-metrics');list.replaceChildren();
  const metrics=[['原算法候选（未采纳）',check?.candidate_e0_eV],['不同尺度的峰位跨度',check?.peak_spread_eV]];
  for(const [name,v] of metrics){
    if(!Number.isFinite(v))continue;
    const dt=document.createElement('dt'),dd=document.createElement('dd');
    dt.textContent=name;dd.textContent=measuredEnergy(v)+' eV';list.append(dt,dd);
  }
  if(check?.step_estimates?.length && Number.isInteger(check.positive_step_windows)){
    const dt=document.createElement('dt'),dd=document.createElement('dd');
    dt.textContent='有可分辨正阶跃的后边窗口';dd.textContent=check.positive_step_windows+' / '+check.step_estimates.length;
    list.append(dt,dd);
  }
  if(check?.display_subsampled){
    $('single-edge-raw').querySelector('figcaption')?.append(' · 已抽样显示');
  }
  const edit=$('single-edge-input');edit.hidden=!!workflow;
  edit.onclick=()=>{closeDialog('single-edge-dialog');$('edit-dataset').value=id;renderMetadata();openDialog('metadata-dialog');};
  $('single-edge-save').onclick=()=>{
    const data={assessment:row,project_id:record.project_id||S.project.id,input_revision:record.revision??record.input_revision,
      plan_fingerprint:record.plan_fingerprint??record.provenance?.plan_fingerprint??null,workflow_id:workflow?.id??null};
    const ref=workflow?.id||record.plan_fingerprint;
    downloadResponse(new Response(new Blob([JSON.stringify(data,null,2)],{type:'application/json'})),
      'WebXAS-edge-assessment-'+id+'-'+ref.slice(0,12)+'.json');
  };
  openDialog('single-edge-dialog');
}
