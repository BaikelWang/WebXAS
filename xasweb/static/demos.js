'use strict';

const filters = [
  ['全部', null], ['光谱处理与绘图', ['znse', 'difference', 'preedge', 'wavelet']],
  ['XANES 与组分', ['difference', 'preedge', 'lcf', 'decomposition']],
  ['EXAFS 拟合', ['znse', 'joint']], ['多谱与序列', ['series', 'decomposition', 'joint']]
];
const labels = {F01:'原始谱与背景',F02:'归一化谱与差谱',F03:'导数与预边',F04:'k 空间',F05:'R 空间',
  F06:'小波分析',F07:'拟合与残差',F08:'路径贡献',F09:'参考组分',F10:'状态趋势与热图',F11:'拟合诊断',F13:'PCA 与 MCR'};
const $ = id => document.getElementById(id);

function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined && text !== null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}

function link(label, url, cls) {
  const n = el('a', label, cls);
  n.href = url;
  return n;
}

async function request(url, options) {
  const response = await fetch(url, options);
  const body = await response.json();
  if (!response.ok) throw Error(body.detail || body.message || '请求未完成，请重试。');
  return body;
}

function caseUrl(id) { return '/demos?case=' + encodeURIComponent(id); }
function apiUrl(id) { return '/api/demos/' + encodeURIComponent(id); }

function card(c, featured) {
  const a = link('', caseUrl(c.id), 'demo-card'+(featured?' card-feature':''));
  const art = el('div', null, 'art');
  const image = el('img');
  image.alt = ''; image.loading = featured ? 'eager' : 'lazy'; image.src = apiUrl(c.id) + '/preview';
  art.append(image);
  const body = el('div', null, 'card-text');
  body.append(el('p', c.kind, 'kind'), el('h2', c.title), el('p', c.sample, 'sample'));
  if (featured) body.append(el('span', '查看示例 →', 'read'));
  a.append(art, body);
  return a;
}

function shelf(cases) {
  if (!cases.length) {
    $('load-state').textContent = '此安装尚未配置实测示例库。';
    return;
  }
  const buttons = [];
  function select(idx) {
    for (const [i, b] of buttons.entries()) b.setAttribute('aria-pressed', String(i === idx));
    const chosen = filters[idx][1];
    const group = chosen ? cases.filter(c => chosen.includes(c.id)) : cases;
    $('shelf').replaceChildren(...group.map(c => card(c, c.id === 'znse' && idx === 0)));
  }
  for (const [index, [name]] of filters.entries()) {
    const btn = el('button', name);
    btn.type = 'button'; btn.onclick = () => select(index);
    buttons.push(btn); $('filters').append(btn);
  }
  select(0);
  const coverage = el('details', null, 'sources');
  coverage.append(el('summary', '按功能查找示例'));
  const list = el('ul');
  for (const [family, title] of Object.entries(labels)) {
    const available = cases.filter(c => c.figure_families.includes(family));
    if (!available.length) continue;
    const li = el('li');
    li.append(document.createTextNode(title+'　'));
    available.forEach((c,i) => {
      if (i) li.append(document.createTextNode(' · '));
      li.append(link(c.sample.split(/[，、]/)[0],caseUrl(c.id)));
    });
    list.append(li);
  }
  coverage.append(list); $('intro').append(coverage);
}

function plot(c) {
  const box = el('figure',null,'plot');
  const bar = el('div',null,'selectbar');
  const lbl = el('label','结果图'); lbl.htmlFor = 'panel-select';
  const select = el('select'); select.id = 'panel-select';
  for (const panel of c.panels) select.add(new Option(panel.title,panel.id));
  select.value = c.preview_panel;
  if (select.selectedIndex < 0) select.selectedIndex = 0;
  const img = el('img');
  const links = el('div',null,'file-links');
  function change() {
    const item = c.panels[select.selectedIndex];
    if (!item) return;
    const root = apiUrl(c.id) + '/panels/' + encodeURIComponent(item.id) + '/';
    img.alt = item.title; img.src = root+'png';
    links.replaceChildren();
    for (const [fmt,label] of [['png','下载图片'],['csv','下载数据 CSV'],['pdf','矢量 PDF'],['npz','数组 NPZ']]) {
      if (item.formats.includes(fmt)) links.append(link(label,root+fmt+'?download=true'));
    }
  }
  select.onchange = change; bar.append(lbl,select); box.append(bar,img,links); change();
  return box;
}

function actions(c, host) {
  const buttons = el('div',null,'actions');
  const open = el('button','打开示例工作台','primary');
  const replay = el('button','复算并对照','secondary');
  const cancel = el('button','取消复算','secondary'); cancel.hidden = true;
  const feed = el('div',null,'result-log'); feed.setAttribute('role','status');
  let cancelJob;
  cancel.onclick = async () => {
    if (!cancelJob) return;
    cancel.disabled = true;
    try { await cancelJob(); feed.textContent = '已请求取消，正在等待任务结束。'; }
    catch(e) { feed.textContent = e.message; }
  };
  async function start(again) {
    open.disabled = replay.disabled = true;
    let instance;
    try {
      feed.textContent = '正在创建独立工程…';
      instance = await request(apiUrl(c.id)+'/open', {method:'POST'});
      if (!again) { location.assign(instance.url); return; }
      const result = await window.replayDemo(c.id, instance, {
        onProgress: msg => {feed.textContent = msg;},
        onJob: job => {
          cancelJob = job?.cancel; cancel.hidden = !cancelJob; cancel.disabled = false;
        }
      });
      const v = result.comparison;
      const message = v.passed ? '复算一致。'+v.figures+' 张图的 '+v.arrays+' 组科学数组通过对照。'
                               : '复算已完成，存在超出容差的差异。';
      const check = el('details');
      check.append(el('summary','数值对照明细'));
      check.append(el('p','最大绝对差 '+v.max_abs_difference+'，绝对容差 '+v.atol+'，相对容差 '+v.rtol+'。'));
      if (v.additional_annotations?.length) check.append(el('p',v.additional_annotations.length+' 项新版图注指标缺少历史对照。'));
      if (v.mismatches?.length) {
        const problems = el('ul');
        for (const m of v.mismatches.slice(0,5)) problems.append(el('li',m.location+' · '+m.reason));
        check.append(problems);
      }
      feed.replaceChildren(el('div',message),check,link('查看本次复算工程 →', result.url));
    } catch (e) {
      feed.replaceChildren(el('div',e.message || '任务未完成。'));
      if (instance) feed.append(link('打开本次工程 →',instance.url));
    } finally {
      cancelJob = null; cancel.hidden = true; open.disabled = replay.disabled = false;
    }
  }
  open.onclick = () => start(false); replay.onclick = () => start(true);
  buttons.append(open,replay,cancel); host.append(buttons,feed);
}

function detail(c) {
  $('intro').hidden = true; const host = $('detail'); host.hidden = false;
  document.title = c.title+' · WebXAS 实测示例';
  const heading = el('div',null,'detail-title');
  heading.append(el('h1',c.title),el('p',c.sample+' · '+c.figure_count+' 张独立图'));
  const row = el('div',null,'reader');
  const notes = el('aside',null,'notes');
  notes.append(el('p',c.kind,'kind'),el('h2','结果与参照'),el('p',c.metric),el('p',c.scope,'scope'),el('hr'));
  actions(c,notes);
  row.append(plot(c),notes);
  const guide = el('section',null,'guide');
  const ol = el('ol'); for (const step of c.steps) ol.append(el('li',step));
  guide.append(el('h2','动手试一遍'),ol,el('p',c.verify));
  const practice = el('p',null,'scope');
  practice.textContent='「复算并对照」沿用已保存的处理谱，重新运行分析与绘图，逐图比较科学数组。';
  guide.append(practice);
  if (c.id === 'znse') {
    const repeat = el('button','从原始计数重算','secondary');
    const status = el('div',null,'result-log'); status.setAttribute('role','status');
    repeat.onclick = async () => {
      repeat.disabled = true;
      try {
        const r = await window.runRawZnSe({onProgress: msg => { status.textContent = msg; }});
        const label = r.passed ? '通过 0.0001 Å 的复算容差。' : '超出 0.0001 Å 的复算容差。';
        status.replaceChildren(el('div','Zn–Se 距离 '+Number(r.distance).toFixed(5)+' Å。'+label),
                               link('打开从原始数据生成的工程 →',r.url));
      } catch(e) { status.textContent=e.message || '原始数据复算未完成。'; }
      finally { repeat.disabled = false; }
    };
    guide.append(el('p','也可以从两路透射计数开始，依次完成通道映射、背景扣除、FEFF 路径拟合和出图。'),repeat,status);
  }
  const sources = el('details',null,'sources'); sources.append(el('summary','数据出处与方法'));
  const list = el('ul');
  const items = [[ '下载可重开的示例工程',apiUrl(c.id)+'/archive'],['查看算法与适用条件','/methods#'+encodeURIComponent(c.method_anchor)]];
  if(c.id==='znse')items.push(['从原始透射计数完整复算 ZnSe（脚本与配方）','https://github.com/BaikelWang/WebXAS/releases/download/v0.5.2-rc.5/WebXAS-ZnSe-replay.zip']);
  for (const src of c.sources) if (/^https?:\/\//.test(src.url)) items.push([src.label,src.url]);
  for (const [label,url] of items) {const li=el('li');li.append(link(label,url));list.append(li);}
  sources.append(list);host.append(link('← 全部实测示例','/demos','back'),heading,row,guide,sources);
}

(async () => {
  try {
    const id = new URLSearchParams(location.search).get('case');
    const exercise = new URLSearchParams(location.search).get('exercise');
    if (id) detail(await request(apiUrl(id)));
    else if (exercise) exercisePage((await request('/api/demo-exercises')).exercises.find(x => x.id === exercise));
    else {
      const [primary,more] = await Promise.all([request('/api/demos'),request('/api/demo-exercises')]);
      shelf(primary.cases); exerciseShelf(more.exercises);
    }
    if ($('shelf').childElementCount || !$('detail').hidden) $('load-state').textContent='';
  } catch (e) { $('load-state').replaceChildren(el('span',e.message+'　'),link('返回全部示例','/demos')); }
})();
