'use strict';

function exerciseShelf(items) {
  if (!items.length) return;
  const section = el('section',null,'exercise-index');
  section.append(el('h2','专项练习'));
  const grid = el('div',null,'exercise-grid');
  for (const x of items) {
    const row = link('', '/demos?exercise='+encodeURIComponent(x.id),'exercise-link');
    row.append(el('strong',x.title),el('span','→'));grid.append(row);
  }
  section.append(grid); $('intro').insertBefore(section, $('intro').querySelector('.sources'));
}

function exercisePage(x) {
  $('intro').hidden = true;
  const host = $('detail');host.hidden = false;
  if (!x) throw Error('未安装此专项练习。');
  document.title=x.title+' · WebXAS 专项练习';
  const title=el('div',null,'detail-title');
  title.append(el('h1',x.title));
  if(x.sample) title.append(el('p',x.sample));
  const row=el('div',null,'reader');
  const result=el('section',null,'notes');
  result.append(el('h2','结果与参照'),el('p',x.metric),el('p',x.scope,'scope'));
  const buttons=el('div',null,'actions');
  const feed=el('div',null,'result-log');feed.setAttribute('role','status');
  function button(label,starter) {
    const b=el('button',label,starter?'secondary':'primary');
    b.onclick=async()=>{
      for (const child of buttons.children) child.disabled=true;
      feed.textContent='正在创建独立工程…';
      try {
        const item=await request('/api/demo-exercises/'+encodeURIComponent(x.id)+'/open'+(starter?'?starter=true':''),{method:'POST'});
        location.assign(item.url);
      } catch(e) {
        feed.textContent=e.message;
        for (const child of buttons.children) child.disabled=false;
      }
    };
    return b;
  }
  buttons.append(button('打开已验证的工程',false));
  if(x.has_starter) buttons.append(button('从起始工程练习',true));
  result.append(buttons,feed);
  const guide=el('section',null,'notes');guide.append(el('h2','动手试一遍'));
  const steps=el('ol');for (const step of x.steps) steps.append(el('li',step));guide.append(steps);
  const chart=el('figure',null,'exercise-art');
  const img=el('img');img.src='/api/demo-exercises/'+encodeURIComponent(x.id)+'/preview';
  img.alt=x.id==='cif-feff'?'已生成的三条 FEFF 散射路径':x.title+'的实测结果图';
  chart.append(img);row.append(chart,result);
  const sources=el('section',null,'sources');
  sources.append(el('h2','数据出处'));
  const links=el('div',null,'file-links');
  const refs=x.sources?.length?x.sources:[{label:x.source_label||'原始实验资料',url:x.source_url}];
  for(const src of refs) if(/^https?:\/\//.test(src.url)) links.append(link(src.label,src.url));
  links.append(link('下载本例工程','/api/demo-exercises/'+encodeURIComponent(x.id)+'/archive'));
  sources.append(links);
  if(x.license) sources.append(el('p',x.license,'scope'));
  host.append(link('← 全部实测示例','/demos','back'),title,row,guide,sources);
}
