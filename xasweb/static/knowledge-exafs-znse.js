"use strict";

const base = "/api/knowledge/cases/exafs-znse";
const repository = "https://github.com/xraypy/xraylarch/blob/2026.3.1/examples/";
const find = (selector) => document.querySelector(selector);
const tabs = Array.from(document.querySelectorAll("[data-tab]"));
const plots = {
  detectors: ["detectors.png", "入射与透射探测器信号。",
    "原始列 D1、D2 分别记录 I₀、I₁。列 P1 为能量，P2 为采集时间，所有点均为 1 s。"],
  absorption: ["absorption.png", "相对吸收量、AUTOBK 背景与 EXAFS 能标起点。",
    "按 μ(E) = ln(I₀/I₁) 得到相对吸收。原记录的探测通道增益不同，相对吸收带有边前基线偏置。9666 eV 用于将能量转换为 k。"],
  weighted: ["weighted-chi.png", "AUTOBK 提取的实测 k² 加权 χ(k)，标出 k 拟合区间。",
    "扣除平滑吸收背景后得到 χ(k)，乘以 k² 便于查看较高 k 的振荡。阴影标出名义 k 窗，Kaiser 窗在两侧逐渐衰减。"],
  fit: ["cover.png", "实测与单路径模型的 R 空间模叠加，标出第一峰和拟合距离。",
    "实测与 Zn–Se 单路径模型的傅里叶模。未校相位的第一峰约为 2.12 Å，模型给出的 Zn–Se 距离约为 2.449 Å。"],
  residual: ["residual.png", "按 R 展示实测减模型的实部与虚部残差。",
    "拟合同时使用 R 空间的实部与虚部。查看两种分量的残差可以检查模值叠图遮蔽的相位偏差。残差采用数据减模型。"],
};
const positions = {
  method: {
    title: "XrayLarch · ZnSe 教学算例",
    locator: "§14.8.13 · 图 14.8.13.1–2 · Table of ZnSe Results",
    link: "https://xraypy.github.io/xraylarch/xafs_feffit.html#example-6-testing-exafs-sensitivity-to-z",
    summary: "官方手册用已知的四面体 ZnSe 比较不同候选散射体。网页所示 Python 版本中，Se 与 Br 的约化 χ² 分别为 6.28 与 6.72。",
    plot: "fit",
    caption: "WebXAS 依据同一教学实测谱重绘。阴影是本专题实际拟合的 R 区间，虚线标出未校相位的实测峰与路径拟合所得键长。",
  },
  macro: {
    title: "XrayLarch 2026.3.1 · 固定标签宏",
    locator: "doc_feffit6.lar · L7–L11、L66–L85",
    link: repository + "feffit/doc_feffit6.lar#L7-L11",
    summary: "原宏以 I₀ 与 I₁ 的比值计算吸收，在 9666 eV、Rbkg = 1.25 Å 下提取 χ(k)。工作台在可支持的 3.0–11.9 Å⁻¹ 区间复算。",
    plot: "weighted",
  },
  scan: {
    title: "XrayLarch 2026.3.1 · EPICS 原始扫描",
    locator: "znse_zn_xafs.001 · L28–L44",
    link: repository + "xafsdata/znse_zn_xafs.001#L28-L44",
    summary: "文件头提供扫描区段、起止时间、点数和通道定义。扫描于 2008 年 4 月 10 日 16:50:32–17:00:25 记录。",
    plot: "detectors",
  },
  path: {
    title: "XrayLarch 2026.3.1 · Zn–Se FEFF 路径",
    locator: "feff_znse.dat · L13–L18",
    link: repository + "feffit/Feff_ZnSe/feff_znse.dat#L13-L18",
    summary: "原始文件给出 2 个路径段、Zn 与 Se 的几何坐标、4 重简并度及 2.4541 Å 的参考半路径长度。",
    plot: "fit",
  },
  paper: {
    title: "Sier 等 2020 · 独立 ZnSe 双边实验",
    locator: "J. Synchrotron Rad. 27, 1262–1277 · §2、§7、图 14、表 2",
    link: "https://doi.org/10.1107/S1600577520010097",
    summary: "作者用三种厚度的室温 ZnSe 薄片做独立实测。图 14 展示 Zn 和 Se 两个吸收边的 k 空间拟合及实验误差，表 2 给出两边拟合的第一近邻 Zn–Se 键长。",
  },
};

function showPane() {
  const key = location.hash.slice(1);
  const current = tabs.some((tab) => tab.dataset.tab === key) ? key : "read";
  for (const tab of tabs) {
    const active = tab.dataset.tab === current;
    if (active) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
    document.getElementById(tab.dataset.tab).hidden = !active;
  }
}

function setPressed(selector, key, value) {
  document.querySelectorAll(selector).forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset[key] === value));
  });
}

function setPlot(prefix, key, caption) {
  const [filename, description, defaultCaption] = plots[key];
  const image = find(`#${prefix}-image`);
  const url = `${base}/assets/${filename}`;
  image.src = url;
  image.alt = description;
  find(`#${prefix}-fullsize`).href = url;
  find(`#${prefix}-caption`).textContent = caption || defaultCaption;
}

function setPosition(key) {
  const position = positions[key];
  setPressed("[data-position]", "position", key);
  find("#source-title").textContent = position.title;
  find("#source-position").textContent = position.locator;
  find("#position-link").href = position.link;
  find("#position-summary").textContent = position.summary;
  find("#source-chart").hidden = !position.plot;
  find("#source-literature").hidden = Boolean(position.plot);
  if (position.plot) setPlot("source", position.plot, position.caption);
}

window.addEventListener("hashchange", showPane);
showPane();

document.querySelectorAll("[data-position], [data-source-link]").forEach((control) => {
  control.addEventListener("click", () => setPosition(control.dataset.position || control.dataset.sourceLink));
});
document.querySelectorAll("[data-plot]").forEach((control) => {
  control.addEventListener("click", () => {
    const key = control.dataset.plot;
    setPressed("[data-plot]", "plot", key);
    setPlot("spectra", key);
  });
});

const launch = find("#workbench");
const status = find("#launch-status");
launch.addEventListener("click", async () => {
  launch.disabled = true;
  status.dataset.error = "false";
  status.textContent = "正在载入实测谱、路径和拟合设置…";
  try {
    const response = await fetch(`${base}/setup/open`, {method: "POST"});
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "工作台暂时无法打开。");
    const href = data.url || data.workbench_url;
    const destination = new URL(href || "", location.href);
    if (destination.origin !== location.origin || destination.pathname !== "/auto" || !destination.searchParams.has("project")) {
      throw new Error("工作台地址无效，请重新打开。");
    }
    location.assign(destination.href);
  } catch (error) {
    status.dataset.error = "true";
    status.textContent = error instanceof Error && error.name === "Error" ? error.message : "无法连接工作台，请重试。";
    launch.disabled = false;
  }
});

window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    launch.disabled = false;
    status.textContent = "";
  }
});

async function loadChiAudit() {
  const status = find("#chi-audit-status");
  try {
    const response = await fetch(base + "/assets/chi2-review.json");
    if (!response.ok) throw new Error();
    const data = await response.json();
    const body = find("#chi-audit-rows");
    for (const row of data.rows) {
      const tr = document.createElement("tr");
      const title = document.createElement("th");
      title.scope = "row";
      title.textContent = row.name;
      tr.append(title);
      for (const [number, digits] of [[row.redchi,2],[row.rfactor,5],[row.distance_A,4]]) {
        const td = document.createElement("td");
        td.textContent = number.toFixed(digits);
        tr.append(td);
      }
      body.append(tr);
    }
    for (const finding of data.findings) {
      const p = document.createElement("p");
      const key = document.createElement("strong");
      key.textContent = finding.title + " ";
      p.append(key, document.createTextNode(finding.text));
      find("#chi-audit-findings").append(p);
    }
    find("#chi-audit-caption").textContent = data.caption;
    find("#chi-audit-record").hidden = false;
    status.hidden = true;
  } catch {
    status.textContent = "复核记录暂时无法读取，可以刷新重试。";
  }
}
if (location.hash === "#audit") loadChiAudit();
else window.addEventListener("hashchange", function showAudit() {
  if (location.hash !== "#audit") return;
  window.removeEventListener("hashchange", showAudit);
  loadChiAudit();
});
