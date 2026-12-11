(() => {
  "use strict";

  const api = "/api/knowledge/cases/iron-oxide/tailings";
  const get = id => document.getElementById(id);
  const panel = get("iron-tailings");
  const form = get("iron-tailings-form");
  const sample = get("iron-tailings-sample");
  const open = get("iron-tailings-open");
  const status = get("iron-tailings-status");
  const retry = get("iron-tailings-retry");
  let data;
  let loading = false;
  let opening = false;

  function message(value) {
    status.textContent = value;
    status.hidden = !value;
  }

  function format(number) {
    return Number.isFinite(number) ? number.toFixed(5) : "—";
  }

  function renderArm(arm) {
    const row = document.createElement("tr");
    const label = document.createElement("th");
    label.scope = "row";
    label.textContent = arm.label;
    row.append(label);
    for (const value of [arm.positive_checks, arm.detected, arm.missed, arm.abstained, format(arm.median_rms)]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    return row;
  }

  function renderSelection() {
    const selected = data.specimens.find(specimen => specimen.id === sample.value);
    if (!selected) return;
    const xrd = selected.eligible ? "纳入 XRD 阳性计分。" : "无可核对的 XRD 阳性标签。";
    const span = selected.reference_span === "requires_negative_coefficient"
      ? " 有符号诊断的最小系数为 " + format(selected.min_signed_coefficient) + "，提示参比谱覆盖不足。"
      : "";
    get("iron-tailings-selection").textContent = xrd + " 同研究参比拟合 RMS 为 " + format(selected.rms) + "。" + span;
  }

  function readSelection() {
    if (!data) return;
    const requested = new URL(location.href).searchParams.get("tailings-sample");
    sample.value = data.specimens.some(specimen => specimen.id === requested) ? requested : data.example_id;
    renderSelection();
  }

  async function load() {
    if (panel.closest("[hidden]") || loading || data) return;
    loading = true;
    retry.hidden = true;
    message("正在读取铁尾矿复算记录…");
    try {
      const response = await fetch(api);
      if (!response.ok) throw new Error();
      const record = await response.json();
      const {specimens, arms, summary, example_id: exampleId} = record;
      if (!specimens.some(specimen => specimen.id === exampleId) || !arms.length) throw new Error();

      sample.replaceChildren(...specimens.map(specimen => new Option(specimen.id + " · " + specimen.label, specimen.id)));
      get("iron-tailings-rows").replaceChildren(...arms.map(renderArm));
      get("iron-tailings-summary").textContent =
        "共处理 " + summary.processed_fraction_units + " 个整样或筛分粒级，来自 " + summary.sampling_groups
        + " 个母样组，共完成 " + summary.fit_count + " 次拟合。其中 " + summary.eligible_fraction_units
        + " 个单元有可核对的 XRD 阳性标签，集中在 " + summary.positive_sampling_groups + " 个母样组内。";
      data = record;
      readSelection();
      get("iron-tailings-results").hidden = false;
      sample.disabled = open.disabled = false;
      message("");
    } catch {
      message("铁尾矿复算记录读取失败，请重试。");
      retry.hidden = false;
    } finally {
      loading = false;
    }
  }

  retry.addEventListener("click", load);
  window.addEventListener("hashchange", load);
  window.addEventListener("popstate", readSelection);
  load();

  sample.addEventListener("change", () => {
    const url = new URL(location.href);
    url.searchParams.set("tailings-sample", sample.value);
    history.replaceState(history.state, "", url);
    renderSelection();
  });

  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (!data || opening) return;
    opening = true;
    sample.disabled = open.disabled = true;
    message("正在建立同研究参比复算项目…");
    try {
      const response = await fetch(api + "/" + encodeURIComponent(sample.value) + "/open", {method: "POST"});
      if (!response.ok) throw new Error();
      const {workbench_url: target} = await response.json();
      const url = new URL(target, location.origin);
      if (url.origin !== location.origin || url.pathname !== "/auto") throw new Error();
      location.assign(url.href);
    } catch {
      message("同研究参比复算项目未能打开，请重试。");
      sample.disabled = open.disabled = opening = false;
    }
  });
})();
