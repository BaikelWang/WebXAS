(() => {
  "use strict";
  const api = "/api/knowledge/cases/iron-oxide";
  const asset = api + "/assets/";
  const get = id => document.getElementById(id);
  const tabs = ["read", "spectra", "results", "blind", "references"];
  const pages = {
    8: ["第 8 页 · 样品体系", "Praetz 等原文第 8 页，样品体系与参考材料"],
    10: ["第 10 页 · Table 1", "Praetz 等原文第 10 页，Table 1 列出独立称量值与原文拟合量"],
    12: ["第 12 页 · XAFS – model mixtures", "Praetz 等原文第 12 页，模型混合物的线性组合拟合条件"]
  };
  let record;
  let opening = false;
  let blindLoaded = false;
  const branch = () => new URL(location.href).searchParams.get("branch") === "mdr" ? "mdr" : "paired";

  function selectPage(number) {
    const [label, description] = pages[number];
    get("page-label").textContent = label;
    get("paper-page").src = asset + "paper-page-" + number + ".png";
    get("paper-page").alt = description;
    const pdf = asset + "praetz2025.pdf#page=" + number;
    get("page-open").href = pdf;
    get("paper-link").href = pdf;
    for (const button of document.querySelectorAll("[data-page]")) {
      button.setAttribute("aria-pressed", String(Number(button.dataset.page) === number));
    }
  }

  function showSection() {
    const fragment = location.hash.slice(1);
    let tab = tabs.includes(fragment) ? fragment : "read";
    if (fragment === "rule-applicability") tab = "spectra";
    if (fragment.startsWith("blind-")) tab = "blind";
    if (fragment.startsWith("ore-holdout") || fragment.startsWith("iron-tailings")) tab = "references";
    if (["reference-method", "reference-sources", "reference-replay", "reference-selected", "reference-calibration"].includes(fragment)) tab = "references";
    for (const id of tabs) {
      get(id).hidden = id !== tab;
      const link = document.querySelector('[data-tab="' + id + '"]');
      if (id === tab) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    if (tab === "blind") renderBlind();
    const anchor = get(fragment);
    if (anchor && fragment !== tab && get(tab).contains(anchor)) {
      requestAnimationFrame(() => anchor.scrollIntoView({block:"nearest"}));
    }
  }

  function renderRun() {
    const key = branch();
    const paired = key === "paired";
    for (const button of document.querySelectorAll("[data-run]")) {
      button.setAttribute("aria-pressed", String(button.dataset.run === key));
    }
    if (!record) return;
    const run = record.runs[key];
    const label = record.references[key].label;
    get("truth").textContent = record.sample.weighed_hematite_wt_pct.toFixed(1) + " wt%";
    get("converted-label").textContent = paired ? "条件换算" : "形式换算 · 仅供比较";
    get("converted").textContent = run.formal_wt_pct.toFixed(2) + " wt%";
    get("error").textContent = (run.signed_error_pp >= 0 ? "+" : "") + run.signed_error_pp.toFixed(2) + " pp";
    get("scope-label").textContent = run.interpretation_label;
    get("scope-label").classList.toggle("warning", !paired);
    get("interpretation").textContent = paired
      ? "同批端元和称量支持这条已知两相样品的条件比较。按原窗口、前处理及两相总质量解释该换算值。"
      : "跨设施参考在这条已称量样品上产生明显偏差。这里的形式换算只衡量偏差，不能作为样品的质量组成报告。";
    get("run-plot").src = asset + "fit-" + key + ".png";
    get("run-plot").alt = label + "的实测目标谱、线性组合拟合及残差";
    get("run-plot").hidden = false;
    get("plot-caption").textContent = label + "。上图为目标谱与拟合，下图为残差，两组使用相同坐标尺度。";
    get("run-details").textContent = "赤铁矿光谱系数 " + run.hematite_coefficient.toFixed(6)
      + "，磁铁矿系数 " + run.magnetite_coefficient.toFixed(6) + "，展平吸收 RMS "
      + run.rms_flat.toFixed(6) + "，拟合点数 " + run.n_fit + "。pp 表示质量百分比的百分点差。";
    get("workbench").textContent = paired ? "用同批胶带参考复算 →" : "用 SPring-8 外部参考复算 →";
    get("workbench").disabled = opening;
  }

  async function loadRecord() {
    get("data-status").hidden = false;
    get("data-status").textContent = "正在读取归档数值…";
    get("retry-data").hidden = true;
    try {
      const response = await fetch(api, {headers:{Accept:"application/json"}});
      if (!response.ok) throw new Error();
      const result = await response.json();
      if (!result.runs?.paired || !result.runs?.mdr || !result.references?.paired || !result.references?.mdr) throw new Error();
      record = result;
      renderRun();
      get("data-status").hidden = true;
    } catch {
      record = null;
      get("workbench").disabled = true;
      get("data-status").textContent = "归档数值暂时无法读取。";
      get("retry-data").hidden = false;
    }
  }

  async function openWorkbench() {
    if (!record || opening) return;
    opening = true;
    get("workbench").disabled = true;
    for (const button of document.querySelectorAll("[data-run]")) button.disabled = true;
    get("launch-status").textContent = "正在为这组参考准备独立项目…";
    try {
      const response = await fetch(api + "/" + branch() + "/open", {method:"POST",headers:{Accept:"application/json"}});
      if (!response.ok) throw new Error();
      const result = await response.json();
      const target = new URL(result.url, location.origin);
      if (target.origin !== location.origin || target.pathname !== "/auto" || !target.searchParams.get("project")) throw new Error();
      location.assign(target.href);
    } catch {
      opening = false;
      for (const button of document.querySelectorAll("[data-run]")) button.disabled = false;
      get("workbench").disabled = false;
      get("launch-status").textContent = "未能打开工作台配置。请重新点击复算。";
    }
  }

  for (const button of document.querySelectorAll("[data-run]")) {
    button.addEventListener("click", () => {
      const url = new URL(location.href);
      url.searchParams.set("branch", button.dataset.run);
      history.replaceState(null, "", url);
      get("launch-status").textContent = "";
      renderRun();
    });
  }

  const decisions = {screen_detected:"检出", below_threshold:"低于阈值", abstained:"暂不判定"};
  async function renderBlind() {
    if (blindLoaded) return;
    blindLoaded = true;
    try {
      const response = await fetch(api + "/blind");
      if (!response.ok) throw Error();
      const data = await response.json();
      get("blind-positive").textContent = data.summary.eligible_positive + " 例";
      get("blind-primary").textContent = data.summary.primary_detected + " / " + data.summary.eligible_positive;
      get("blind-secondary").textContent = data.summary.secondary_detected + " / " + data.summary.eligible_positive;
      get("blind-note").textContent = data.summary.note;
      get("blind-locator").textContent = data.independent_evidence.locator;
      if (data.independent_evidence.supplement_url) {
        get("blind-supplement").href = data.independent_evidence.supplement_url;
        get("blind-supplement").hidden = false;
      }
      const options = new URL(location.href).searchParams;
      const body = get("blind-rows");
      for (const row of data.samples) {
        const line = document.createElement("tr");
        const cells = [row.id, row.evidence, ...[row.primary, row.secondary].map(fit =>
          (fit.coefficient == null ? "—" : fit.coefficient.toFixed(3)) + " · " + decisions[fit.decision]
        )];
        for (const value of cells) {
          const td = document.createElement("td");
          td.textContent = value;
          line.append(td);
        }
        body.append(line);
        get("blind-sample").add(new Option(row.id, row.id));
      }
      if (get("blind-sample").querySelector('option[value="'+CSS.escape(options.get("sample")||"")+'"]')) {
        get("blind-sample").value = options.get("sample");
      } else if (data.summary.default_sample) {
        get("blind-sample").value = data.summary.default_sample;
      }
      if (["BSRF_1W1B","KEK_PF_12C"].includes(options.get("reference"))) {
        get("blind-reference").value = options.get("reference");
      }
      get("blind-sample").disabled = false;
      get("blind-replay").disabled = false;
      get("blind-status").hidden = true;
      get("blind-content").hidden = false;
    } catch {
      get("blind-status").textContent = "盲测记录暂时无法读取。";
      blindLoaded = false;
    }
  }

  get("blind-replay").addEventListener("click", async () => {
    const control = get("blind-replay");
    control.disabled = true;
    get("blind-open-status").textContent = "正在准备实测谱和参考谱…";
    try {
      const name = encodeURIComponent(get("blind-sample").value);
      const group = encodeURIComponent(get("blind-reference").value);
      const response = await fetch(api + "/blind/" + name + "/open?reference_set=" + group, {method:"POST"});
      if (!response.ok) throw Error();
      const receipt = await response.json();
      const target = new URL(receipt.url, location.origin);
      if (target.origin !== location.origin || target.pathname !== "/auto" || !target.searchParams.get("project")) throw Error();
      location.assign(target.href);
    } catch {
      control.disabled = false;
      get("blind-open-status").textContent = "工作台暂未打开，请重试。";
    }
  });

  for (const button of document.querySelectorAll("[data-page],[data-open-page]")) {
    button.addEventListener("click", () => selectPage(Number(button.dataset.page || button.dataset.openPage)));
  }
  get("retry-data").addEventListener("click", loadRecord);
  get("workbench").addEventListener("click", openWorkbench);
  window.addEventListener("hashchange", showSection);
  window.addEventListener("popstate", () => { showSection(); renderRun(); });
  showSection();
  loadRecord();
})();
