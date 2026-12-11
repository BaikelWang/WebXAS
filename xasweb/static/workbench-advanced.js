'use strict';
let advancedIntent=null, advancedPending=false;
const transformLabels={kmin:['拟合 k 起点','Å⁻¹'],kmax:['拟合 k 终点','Å⁻¹'],rmin:['拟合 R 起点','Å'],rmax:['拟合 R 终点','Å'],kweight:['拟合 k 权重',''],dk:['窗过渡宽度','Å⁻¹'],window:['窗函数','']};

function previewCurve(row,fields) {
  const points=row.overview || [];
  if(points.length<2) return '';
  const x0=points[0][0], x1=points.at(-1)[0];
  const v=points.map(p=>p[1]), low=Math.min(...v), high=Math.max(...v);
  const X=x=>8+304*Math.max(0,Math.min(1,(x-x0)/(x1-x0||1)));
  const Y=y=>81-72*(y-low)/(high-low||1);
  const xy=points.map(([x,y])=>X(x).toFixed(1)+','+Y(y).toFixed(1)).join(' ');
  const offset=Number(fields.e0);
  const areas=row.kind==='chi'?[[fields.kmin,fields.kmax,'#dce7ef']]:[
    [offset+Number(fields.pre1),offset+Number(fields.pre2),'#deebe5'],
    [offset+Number(fields.norm1),offset+Number(fields.norm2),'#ebe2d6']];
  const bands=areas.filter(([a,b])=>Number.isFinite(a)&&Number.isFinite(b)&&b>a)
    .map(([a,b,c])=>'<rect x="'+X(a)+'" y="5" width="'+(X(b)-X(a))+'" height="79" fill="'+c+'"/>').join('');
  return '<svg role="img" aria-label="实测曲线和所选窗口" viewBox="0 0 320 102">'+bands+
    '<polyline points="'+xy+'" fill="none" stroke="#23544e" stroke-width="1.5"/><text x="8" y="97">'+x0.toFixed(1)+'</text><text x="312" y="97" text-anchor="end">'+x1.toFixed(1)+' '+(row.kind==='chi'?'Å⁻¹':'eV')+'</text></svg>';
}

function renderAdvanced(plan) {
  advancedPending=false;
  const box=$('guided-advanced'), pane=$('guided-advanced-content');
  const rows=plan?.guided_settings||[];
  box.hidden=!rows.length;
  const old=pane.querySelector('select[data-scan]')?.value;
  pane.replaceChildren();
  if(!rows.length) return;
  const choice=document.createElement('select');
  choice.dataset.scan='';choice.setAttribute('aria-label','设置对应光谱');
  rows.forEach(r=>choice.add(new Option(r.filename,r.dataset_id)));
  if(rows.some(r=>r.dataset_id===old)) choice.value=old;
  choice.hidden=rows.length<2;pane.append(choice);
  const body=document.createElement('div');pane.append(body);
  const redraw=()=>{
    const row=rows.find(r=>r.dataset_id===choice.value), id=row.dataset_id, cfg=intent();
    const fit=Boolean(row.model_transform);
    const scoped=fit?(cfg.fit?.transform_overrides?.[id]||{}):{...cfg.processing_overrides,...cfg.dataset_overrides?.[id]};
    const fields=fit?Object.entries(transformLabels).map(([key,[label,unit]])=>({key,label,unit,automatic:row.model_transform[key],value:row.model_transform[key],source:'已审查模型'})):row.fields;
    body.innerHTML='';
    if(row.note){const note=document.createElement('p');note.className='hint';note.textContent=row.note;body.append(note);}
    if(row.recorded?.length){
      const recorded=document.createElement('p');recorded.className='hint';
      recorded.textContent=row.recorded.map(f=>f.label+' '+f.value+' '+f.unit).join('，');body.append(recorded);
    }
    const preview=document.createElement('div');preview.className='adv-curve';body.append(preview);
    const editors={};
    const updatePreview=()=>{const values=Object.fromEntries(fields.map(f=>[f.key,editors[f.key]?.value!==''&&editors[f.key]?.value!=null?Number(editors[f.key].value):f.automatic]));
      preview.innerHTML=fit?'':previewCurve(row,values);};
    const grid=document.createElement('div');grid.className='adv-grid';body.append(grid);
    for(const f of fields) {
      const label=document.createElement('label'), caption=document.createElement('span');
      caption.textContent=f.label+(f.unit?' / '+f.unit:'');label.append(caption);
      const input=document.createElement(f.key==='window'?'select':'input');
      if(f.key==='window'){
        input.add(new Option('自动 · '+f.automatic,''));
        ['hanning','kaiser','welch','sine','parzen'].forEach(s=>input.add(new Option(s,s)));
      }else{
        input.type='number';input.step=['nnorm','kweight','bkg_kweight'].includes(f.key)?'1':'any';
        input.placeholder=f.automatic==null?'自动':'自动 · '+Number(Number(f.automatic).toPrecision(8));
      }
      input.dataset.parameter=f.key;input.value=scoped[f.key]??'';input.title=f.source;
      input.oninput=updatePreview;label.append(input);grid.append(label);editors[f.key]=input;
    }
    updatePreview();
    const hasLCF=cfg.requested_operations?.includes('lcf') && (cfg.reference_ids||[]).length>0;
    let lcfInputs=[];
    if(hasLCF){
      const group=document.createElement('fieldset');const title=document.createElement('legend');
      title.textContent='组分拟合公共窗 / eV';group.append(title);
      for (let i=0;i<2;i++){const x=document.createElement('input');x.type='number';x.step='any';x.placeholder=i?'自动终点':'自动起点';x.setAttribute('aria-label',i?'公共窗终点':'公共窗起点');x.value=cfg.lcf?.window_eV?.[i]??'';group.append(x);lcfInputs.push(x);}
      body.append(group);
    }
    if(!fields.length&&!hasLCF)return;
    const same=document.createElement('input');same.type='checkbox';
    if(rows.length>1&&fields.length){const label=document.createElement('label');label.className='adv-scope';label.append(same,document.createTextNode(' 应用于本次同类光谱'));body.append(label);}
    const line=document.createElement('div');line.className='adv-actions';
    const apply=document.createElement('button'),reset=document.createElement('button');
    apply.type=reset.type='button';apply.textContent='应用设置';reset.textContent='恢复自动';line.append(apply,reset);body.append(line);
    const msg=document.createElement('p');msg.className='hint';msg.setAttribute('role','status');body.append(msg);
    const save=async(resetAll)=>{
      const next={project:S.project.id,mode:cfg.task,scans:{},fit:structuredClone(cfg.fit?.transform_overrides||{}),lcf:structuredClone(cfg.lcf||{})};
      for(const r of rows)next.scans[r.dataset_id]={...cfg.processing_overrides,...cfg.dataset_overrides?.[r.dataset_id]};
      const changes={};
      for(const [key,el] of Object.entries(editors)){
        if(resetAll||el.value==='')continue;
        changes[key]=key==='window'?el.value:Number(el.value);
        if(!el.validity.valid || (key!=='window'&&!Number.isFinite(changes[key]))){msg.textContent='请检查数值格式。';return;}
      }
      for(const r of rows){
        if(r.dataset_id!==id&&(!same.checked||r.kind!==row.kind||Boolean(r.model_transform)!==fit))continue;
        const target=fit?(next.fit[r.dataset_id]??={}):next.scans[r.dataset_id];
        const keys=fit?Object.keys(transformLabels):r.fields.map(f=>f.key);
        for(const key of keys){if(!Object.hasOwn(editors,key))continue;if(Object.hasOwn(changes,key))target[key]=changes[key];else delete target[key];}
      }
      if(hasLCF){
        if(resetAll||lcfInputs.every(x=>x.value==='')){delete next.lcf.window_eV;next.lcf.window_eV=null;}
        else if(lcfInputs.every(x=>x.value!==''&&x.validity.valid)&&Number(lcfInputs[0].value)<Number(lcfInputs[1].value)){next.lcf.window_eV=lcfInputs.map(x=>Number(x.value));}
        else{msg.textContent='请填写递增的公共窗两端，或都留空。';return;}
      }
      advancedIntent=next;S.dirty=true;S.plan=null;S.checkToken++;renderOutput();await preflight();
    };
    apply.onclick=action(()=>save(false));reset.onclick=action(()=>save(true));
    body.oninput=()=>{advancedPending=true;$('analyze').disabled=true;msg.textContent='请应用设置，或恢复自动值。';};
  };
  choice.onchange=redraw;redraw();
}
