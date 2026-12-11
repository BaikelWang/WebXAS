"use strict";
const api = "/api/xas-library";
const $ = id => document.getElementById(id);
const form = $("query");
let records = [], limit = 25, result, matchedInput, csvUrl;

function node(tag, value) {
  const element = document.createElement(tag);
  if (value != null) element.textContent = value;
  return element;
}
function link(label, href) {
  const element = node("a", label);
  element.href = href;
  return element;
}
function source(row, label) {
  try {
    const url = new URL(row.source_url);
    if (url.protocol === "https:" || url.protocol === "http:") {
      const element = link(label, url.href);
      element.target = "_blank";
      element.rel = "noopener";
      return element;
    }
  } catch {}
  return node("span", label);
}
async function request(url, options) {
  const reply = await fetch(url, options);
  if (reply.ok) return reply.json();
  const error = await reply.json().catch(() => null);
  throw Error(typeof error?.detail === "string" ? error.detail : "请求未完成，请检查输入并重试。");
}
const title = row => row.label || row.phase || row.id;
const reference = (row, kind) => api + "/references/" + encodeURIComponent(row.id) + "/" + kind;
function renderRecords() {
  const query = $("filter").value.trim().toLowerCase();
  const rows = records.filter(row => [title(row), row.phase, row.element, row.platform, row.facility, row.creator, row.id]
    .some(value => String(value || "").toLowerCase().includes(query)));
  $("catalog-status").textContent = query ? "匹配 " + rows.length + " 条" : records.length + " 条公开实验记录";
  $("more").hidden = rows.length <= limit;
  $("records").replaceChildren(...rows.slice(0, limit).map(row => {
    const tr = node("tr");
    const origin = node("td");
    origin.append(source(row, row.platform || "出处"));
    if (row.facility) origin.append(" · " + row.facility);
    if (row.source_reviewed === false) origin.append(node("small"," · 来源库待审"));
    const files = node("td");
    if (row.raw_available) files.append(link("原始文件", reference(row, "raw")));
    if (row.curve_available) files.append(link("工作曲线", reference(row, "curve")));
    tr.append(node("td", title(row)), node("td", [row.element, row.edge].filter(Boolean).join(" ")), origin, node("td", row.license), files);
    return tr;
  }));
  if (!rows.length) {
    const tr = node("tr"), td = node("td", "没有匹配的记录。");
    td.colSpan = 5;
    tr.append(td);
    $("records").append(tr);
  }
}
$("filter").addEventListener("input", () => {limit = 25; renderRecords();});
$("more").onclick = () => {limit += 25; renderRecords();};

function plot(canvas, energies, curves, yLabel) {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (!w || !h || energies.length < 2 || !curves.length) return;
  const ratio = devicePixelRatio || 1;
  canvas.width = Math.round(w * ratio);
  canvas.height = Math.round(h * ratio);
  const c = canvas.getContext("2d");
  c.scale(ratio, ratio);
  const left = 54, right = w - 15, top = 12, bottom = h - 39;
  const xmin = energies[0], xmax = energies.at(-1);
  const ymin = Math.min(0, ...curves.map(curve => Math.min(...curve.values)));
  const ymax = Math.max(...curves.map(curve => Math.max(...curve.values)));
  const viewLow = ymin - (ymax - ymin || 1) * .08;
  const viewHigh = ymax + (ymax - ymin || 1) * .08;
  const x = value => left + (value - xmin) * (right - left) / (xmax - xmin);
  const y = value => bottom - (value - viewLow) * (bottom - top) / (viewHigh - viewLow);
  c.font = "13px Times New Roman, serif";
  c.fillStyle = "#334038";
  for (let i=0; i<=3; i++) {
    const v = viewLow + i * (viewHigh - viewLow) / 3;
    c.textAlign = "right";
    c.fillText(v.toFixed(2), left - 6, y(v) + 4);
    c.strokeStyle = "#dde4db";
    c.beginPath(); c.moveTo(left, y(v)); c.lineTo(right, y(v)); c.stroke();
  }
  for (let i=0; i<=3; i++) {
    const v = xmin + i * (xmax - xmin) / 3;
    c.textAlign = "center";
    c.fillText(v.toFixed(0), x(v), bottom + 16);
  }
  c.fillText(canvas.dataset.axis || "Energy (eV)", (left + right) / 2, h - 4);
  c.save(); c.translate(12,(top + bottom) / 2); c.rotate(-Math.PI / 2);
  c.fillText(yLabel, 0, 0); c.restore();
  c.strokeStyle = "#24322b";
  c.beginPath(); c.moveTo(left,top); c.lineTo(left,bottom); c.lineTo(right,bottom); c.stroke();
  for (const trace of curves) {
    c.beginPath();
    c.strokeStyle = trace.color;
    c.lineWidth = 1.5;
    trace.values.forEach((v,i) => {if(i) c.lineTo(x(energies[i]), y(v)); else c.moveTo(x(energies[i]),y(v));});
    c.stroke();
  }
}
function renderPlot() {
  const row = result?.matches[Number($("compare").value)];
  if (!row) return;
  const main = "#204337", highlight = "#9e562e";
  plot($("overlay"), result.energy, [{values:result.sample,color:main},{values:row.curve,color:highlight}], "Normalized absorption");
  plot($("residual"), result.energy, [{values:row.residual,color:highlight}], "Residual");
  if (csvUrl) URL.revokeObjectURL(csvUrl);
  const csv = ["energy_eV,sample_normalized,reference_normalized,sample_minus_reference",
    ...result.energy.map((energy, i) => [energy,result.sample[i],row.curve[i],row.residual[i]].join(","))].join("\n");
  csvUrl = URL.createObjectURL(new Blob([csv], {type:"text/csv"}));
  $("save-comparison").href = csvUrl;
}
new ResizeObserver(renderPlot).observe($("overlay"));
$("compare").onchange = renderPlot;
form.elements.mode.onchange = () => $("i0-field").hidden = form.elements.mode.value === "mu";
function resetMatch() {
  $("matched").hidden = true;
  $("open-workbench").disabled = true;
  $("open-status").textContent = "";
  matchedInput = null;
  result = null;
}
form.addEventListener("change", resetMatch);
form.onsubmit = async event => {
  event.preventDefault();
  resetMatch();
  $("search").disabled = true;
  const input = new FormData(form);
  $("search-status").textContent = "正在与参考谱比较…";
  try {
    const data = await request(api + "/match", {method:"POST",body:input});
    $("search-status").textContent = data.compared ?
      "已比较 " + data.compared + " 条谱。" + (data.excluded ? " " + data.excluded + " 条未通过能窗或格式检查。" : "") :
      "没有通过当前吸收边、测量方式和能窗筛选的参考谱。";
    if (!data.matches.length) return;
    result = data;
    matchedInput = input;
    $("compare").replaceChildren(...data.matches.map((row, index) => {
      const option = node("option", title(row));
      option.value = index;
      return option;
    }));
    $("matches").replaceChildren(...data.matches.map((row, i) => {
      const div = node("div"), input = node("input"), label = node("label", title(row)), more = node("div");
      div.className = "match-row";
      input.type = "checkbox"; input.value = row.id; input.id = "match-" + i;
      label.htmlFor = input.id;
      label.append(node("small", [row.facility || row.platform, row.mode, row.calibration].filter(Boolean).join(" · ")));
      more.append(node("small", row.rmse.toFixed(4)), source(row, "出处"));
      input.onchange = () => $("open-workbench").disabled = !$("matches").querySelector("input:checked");
      div.append(input,label,more);
      return div;
    }));
    const windows = data.windows_eV_from_nominal;
    $("match-method").textContent = "以 " + data.nominal_eV + " eV 为名义边位。边前 " + windows.baseline.join(" 至 ") +
      " eV 线性扣底，边后 " + windows.normalization.join(" 至 ") + " eV 均值归一化，在 " + windows.score.join(" 至 ") +
      " eV 比较。两条谱保留原始能轴，采样网格为 0.25 eV。";
    $("matched").hidden = false;
    renderPlot();
  } catch (error) {
    $("search-status").textContent = error.message;
  } finally {
    $("search").disabled = false;
  }
};
$("open-workbench").onclick = async () => {
  if (!matchedInput) return;
  const selected = Array.from($("matches").querySelectorAll("input:checked"));
  if (selected.length > 6) {$("open-status").textContent = "最多选择六条实验参考谱。";return;}
  const input = new FormData();
  for (const [name,value] of matchedInput) input.append(name,value);
  for (const row of selected) input.append("reference_ids",row.value);
  $("open-workbench").disabled = true;
  $("open-status").textContent = "正在准备项目…";
  try {
    const receipt = await request(api + "/open", {method:"POST",body:input});
    const url = new URL(receipt.url,location.origin);
    if (url.origin !== location.origin || url.pathname !== "/auto" || url.searchParams.get("project") !== receipt.project_id) {
      throw Error("项目地址无效。");
    }
    location.assign(url.href);
  } catch(error) {
    $("open-workbench").disabled = false;
    $("open-status").textContent = error.message;
  }
};

function renderCase(row) {
  const card = node("article");
  const structure = row.structure || {};
  card.append(node("h3", row.label), node("p", [row.element && row.edge ? row.element + " " + row.edge + " 边" : "",(structure.space_group?.label || structure.space_group)].filter(Boolean).join(" · ")));
  if (row.lucida_phase_id) card.append(node("small", "Lucida · " + row.lucida_phase_id));
  const list = node("ul");
  for (const engine of row.engines || []) {
    const seconds = typeof engine.elapsed_s === "number" ? engine.elapsed_s.toFixed(2) + " s" : null;
    const status = ({completed:"已完成",complete:"已完成",ok:"已完成",success:"已完成",succeeded:"已完成",timeout:"超时",failed:"失败",timed_out:"超时",pending:"待计算"})[engine.status] || engine.status;
    list.append(node("li", [engine.id,status,seconds].filter(Boolean).join(" · ")));
  }
  if (list.children.length) card.append(list);
  const evaluation = row.evaluation;
  if (evaluation) {
    if (typeof evaluation.aligned_rmse === "number") card.append(node("p", "对齐 RMSE " + evaluation.aligned_rmse.toFixed(4)));
    const verdicts = {abstained:"暂不判定", qualified:"通过本批候选验证", passed:"通过本批候选验证", pending:"验证待完成",
      incorrect:"候选排序有误", exploratory:"探索性结果", matched:"本批候选匹配", misranked:"候选排序有误"};
    if (evaluation.verdict) card.append(node("p", verdicts[evaluation.verdict] || "见评测报告"));
    if (Number.isInteger(evaluation.rank)) card.append(node("p", "同边候选排名 " + evaluation.rank));
  }
  if (structure.source_url?.startsWith("https://")) card.append(source(structure, "结构出处"));
  const filenames = {case_json:"曲线与指标", curve_csv:"曲线 CSV", bundle:"复算 ZIP", report:"评测报告", cif:"结构 CIF", figure:"对照图"};
  for (const asset of row.downloads || []) {
    const url = api + "/theory/" + encodeURIComponent(row.id) + "/" + encodeURIComponent(asset);
    if (asset === "case_json") {
      const button = node("button", "查看谱图");
      button.className = "secondary";
      button.onclick = () => inspectTheory(url, card, button);
      card.append(button);
    }
    card.append(link(filenames[asset] || asset, url));
  }
  return card;
}
request(api+"/catalog").then(data => {
  records = data.records;
  $("elements").replaceChildren(...[...new Set(records.map(row=>row.element).filter(Boolean))].sort().map(value => {
    const option=node("option"); option.value=value; return option;
  }));
  renderRecords();
}).catch(error => {$("catalog-status").textContent = error.message;});
request(api+"/theory").then(data => {
  $("cases").replaceChildren(...(data.cases.length ? data.cases.map(renderCase) : [node("p","评测案例暂未发布。")]));
}).catch(error => {$("cases").textContent = error.message;});

request(api + "/iron-weighed").then(data => {
  if (!data.rows?.length) return;
  const container = $("iron-weighed");
  const heading = node("h3", "铁氧化物 · 独立称量复算");
  const caption = node("p", "赤铁矿质量分数，单位 wt%。两组使用相同样品和 " + data.window_eV.join("–") + " eV 拟合窗口。");
  caption.className = "note";
  const box = node("div"), table = node("table"), header = node("thead"), body = node("tbody"), headings = node("tr");
  box.className = "table-scroll";
  box.tabIndex = 0;
  for (const name of ["称量", "同批参考", "跨光源参考"]) {
    const th = node("th", name); th.scope = "col"; headings.append(th);
  }
  header.append(headings);
  for (const row of data.rows.filter(item => item.group === "paired")) {
    const cross = data.rows.find(item => item.group === "mdr" && item.blend === row.blend);
    const tr = node("tr");
    for (const value of [row.weighed_hematite_wt_pct,row.formal_conversion_hematite_wt_pct,cross?.formal_conversion_hematite_wt_pct]) {
      tr.append(node("td", value == null ? "—" : value.toFixed(2)));
    }
    body.append(tr);
  }
  table.append(header, body); box.append(table);
  const sources = node("p"); sources.append(source(data,"原始数据"), " · ", source({source_url:data.paper_url},"论文"));
  container.append(heading, caption, box, sources);
}).catch(error => {$("iron-weighed").textContent = error.message;});

async function inspectTheory(url, card, button) {
  button.disabled = true;
  try {
    const asJson = await request(url);
    const curves = (asJson.curves || []).filter(row => row.x?.length > 1 && row.x.length === row.y?.length);
    if (!curves.length) throw Error("没有登记可叠加的公开曲线。");
    const compatible = curves.filter(row => ["published_absolute","native_absolute","element_anchor_shift"].includes(row.energy_basis) &&
      row.x.every((v,i) => Number.isFinite(v) && (!i || v > row.x[i-1]) && Number.isFinite(row.y[i])));
    if (!compatible.length) throw Error("公开曲线无可比较的能轴。");
    const lower = Math.max(...compatible.map(row => row.x[0]));
    const upper = Math.min(...compatible.map(row => row.x.at(-1)));
    if (upper <= lower) throw Error("公开曲线没有共同能区。");
    const energies = Array.from({length:260}, (_,i) => lower + (upper-lower)*i/259);
    const panel = document.querySelector("#case-curves") || node("div");
    panel.id = "case-curves";
    panel.className = "plot-area";
    const canvas = node("canvas");
    canvas.setAttribute("aria-label","公开实测和理论谱");
    const colors = ["#204337","#9e562e","#466991","#785589","#805a2f"];
    const legend = node("div");
    legend.className = "case-legend";
    compatible.forEach((row, i) => {
      const label = node("span", row.label);
      label.style.setProperty("--curve-color", colors[i % colors.length]);
      legend.append(label);
    });
    panel.replaceChildren(node("h3", card.querySelector("h3").textContent), canvas, legend);
    $("cases").after(panel);
    const traces = compatible.map((row,index) => {
      let right = 1;
      return {color:colors[index % colors.length],values:energies.map(value => {
        while (right < row.x.length-1 && row.x[right]<value) right++;
        const left = right-1;
        return row.y[left] + (row.y[right]-row.y[left])*(value-row.x[left])/(row.x[right]-row.x[left]);
      })};
    });
    drawTheory = () => plot(canvas,energies,traces,"Normalized absorption");
    drawTheory();
    panel.scrollIntoView({block:"nearest"});
  } catch(error) {
    const message = node("p",error.message);
    message.className = "note";
    message.setAttribute("role","status");
    card.append(message);
  } finally {button.disabled = false;}
}
let drawTheory = () => {};
window.addEventListener("resize", () => drawTheory());
