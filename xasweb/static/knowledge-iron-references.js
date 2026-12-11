(() => {
  "use strict";

  const api = "/api/knowledge/cases/iron-oxide/reference-library";
  const assets = api + "/assets/";
  const get = id => document.getElementById(id);
  const pane = get("references");
  const sample = get("reference-sample");
  const group = get("reference-group");
  const open = get("reference-open");
  const retry = get("reference-retry");
  const status = get("reference-status");
  const openStatus = get("reference-open-status");
  const callLabels = new Map([
    ["detected", "检出"],
    ["below_threshold", "低于阈值"],
    ["abstained", "诊断弃判"],
    ["unscored", "未计分"]
  ]);
  const coefficientFormat = new Intl.NumberFormat("zh-CN", {maximumFractionDigits: 4});
  const rmsFormat = new Intl.NumberFormat("zh-CN", {maximumFractionDigits: 6});
  let library;
  let loading = false;
  let opening = false;

  function node(tag, content) {
    const element = document.createElement(tag);
    if (content != null) element.textContent = content;
    return element;
  }

  function label(value, fallback) {
    if (typeof value !== "string" || !value.trim()) return fallback;
    return value;
  }

  function condition(value) {
    if (typeof value === "string" && /^(unknown|not reported|n\/a|—|-)$/i.test(value.trim())) return "未知";
    return label(value, "未知");
  }

  function present(number, format) {
    return Number.isFinite(number) ? format.format(number) : "—";
  }

  function tableRow(first, values) {
    const row = node("tr");
    const heading = node("th", first);
    heading.scope = "row";
    row.append(heading, ...values.map(value => node("td", value)));
    return row;
  }

  function groupLabel(id) {
    return library.groups.find(item => item.id === id)?.label || id;
  }

  function comparisonRow(item) {
    return tableRow(label(item.label, groupLabel(item.group)), [
      item.completed ?? "—",
      item.eligible ?? "—",
      item.detected ?? "—",
      item.abstained ?? "—",
      item.below_threshold ?? "—",
      present(item.rms_median, rmsFormat)
    ]);
  }

  function fitValues(row) {
    return [
      present(row.coefficient, coefficientFormat),
      present(row.rms, rmsFormat),
      callLabels.get(row.call) || label(row.call, "—")
    ];
  }

  function allFitRow(row) {
    return tableRow(row.target, [label(row.xrd, "未知"), groupLabel(row.group), ...fitValues(row)]);
  }

  function syncSelection() {
    if (!library) return;
    const params = new URL(location.href).searchParams;
    const selectedSample = params.get("reference-sample");
    const selectedGroup = params.get("reference-group");
    const restoredSample = library.targets.find(item => item.id === selectedSample);
    const defaultSample = library.targets.find(item => item.id === library.default_target) || library.targets[0];
    const restoredGroup = library.groups.find(item => item.id === selectedGroup);
    const defaultGroup = library.groups.find(item => item.id === "same-study") || library.groups[0];
    sample.value = (restoredSample || defaultSample).id;
    group.value = (restoredGroup || defaultGroup).id;
    showSelection();
  }

  function showSelection() {
    const branch = library.groups.find(item => item.id === group.value);
    get("reference-group-scope").textContent = label(branch?.scope, "");
    get("reference-selected-caption").textContent = sample.value + " · 三组参考对照";
    get("reference-selected-rows").replaceChildren(...library.rows.filter(row => row.target === sample.value).map(row => {
      const line = tableRow(groupLabel(row.group), [label(row.xrd, "未知"), ...fitValues(row)]);
      if (row.group === group.value) {
        line.className = "reference-selected-row";
        const selectedLabel = node("span", "（所选参考组）");
        selectedLabel.className = "reference-visually-hidden";
        line.firstElementChild.append(selectedLabel);
      }
      return line;
    }));
  }

  function persistSelection() {
    const url = new URL(location.href);
    url.searchParams.set("reference-sample", sample.value);
    url.searchParams.set("reference-group", group.value);
    history.replaceState(null, "", url);
    openStatus.textContent = "";
    showSelection();
  }

  function sourceAddress(value) {
    try {
      const url = new URL(value);
      if ((url.protocol === "https:" || url.protocol === "http:") && !url.username && !url.password) return url.href;
    } catch {
      return null;
    }
    return null;
  }

  function assetAddress(value) {
    if (typeof value !== "string" || !value) return null;
    try {
      const url = new URL(/^[-\w.]+$/.test(value) ? assets + value : value, location.origin);
      return url.origin === location.origin && url.pathname.startsWith(assets) ? url.href : null;
    } catch {
      return null;
    }
  }

  function link(text, address, {download = false} = {}) {
    const anchor = node("a", text);
    anchor.href = address;
    if (download) {
      anchor.download = "";
    } else {
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
    }
    return anchor;
  }

  function referenceRecord(record) {
    const details = node("details");
    details.className = "reference-record";
    const summary = node("summary");
    const name = label(record.material, record.id || "参考谱");
    const formula = label(record.formula, "");
    const nameAndFormula = formula && !name.includes(formula) ? name + " · " + formula : name;
    const heading = node("strong", label(record.id, "") ? record.id + " · " + nameAndFormula : nameAndFormula);
    const origin = [condition(record.facility), label(record.beamline, "")].filter(Boolean).join(" · ");
    const source = node("span", origin);
    source.className = "reference-record-origin";
    summary.append(heading, source);
    details.append(summary);

    const fields = node("dl");
    for (const [term, value] of [
      ["设施", record.facility],
      ["束线", record.beamline],
      ["采集模式", record.mode],
      ...(record.source_scan_ids?.length ? [["扫描编号", record.source_scan_ids.join("、")]] : []),
      ["样品", record.sample],
      ["能标／铁箔记录", record.calibration],
      ["适用范围", record.scope],
      ["证据等级", record.evidence_use],
      ["能标可比性", record.energy_relation],
      ["源文件 SHA-256", record.source_sha256],
      ["许可", record.license]
    ]) {
      fields.append(node("dt", term), node("dd", condition(value)));
    }
    details.append(fields);

    const links = node("div");
    links.className = "inline-links";
    const landing = sourceAddress(record.source_url);
    const download = assetAddress(record.download);
    const plot = assetAddress(record.plot);
    const audit = assetAddress(record.audit);
    if (landing) links.append(link(label(record.source_label, "原始来源") + " ↗", landing));
    if (download) links.append(link("下载参考数据", download, {download: true}));
    if (plot) links.append(link("查看谱图 ↗", plot));
    if (audit) links.append(link("下载能标核查", audit, {download: true}));
    if (links.childElementCount) details.append(links);
    if (!download && !plot) details.append(node("p", "此条目仅供查源。"));
    return details;
  }

  function renderQualification(data) {
    const panel = get("reference-calibration");
    if (!data?.pairs?.length) return;
    get("reference-qualification-note").textContent = label(data.note, "");
    get("reference-qualification-scope").textContent = label(data.scope, "");
    get("reference-qualification-rows").replaceChildren(...data.pairs.map(row => tableRow(row.label, [
      present(row.rms_source_energy, rmsFormat),
      present(row.rms_foil_registered, rmsFormat)
    ])));
    panel.hidden = false;
  }

  function renderLibrary(data) {
    renderQualification(data.transfer_qualification);
    get("reference-target-count").textContent = data.summary.targets ?? "—";
    get("reference-eligible-count").textContent = data.summary.eligible ?? "—";
    get("reference-unknown-count").textContent = data.summary.unknown ?? "—";
    get("reference-summary-note").textContent = label(data.summary.note, "");
    get("reference-comparison-rows").replaceChildren(...data.comparisons.map(comparisonRow));
    get("reference-all-rows").replaceChildren(...data.rows.map(allFitRow));
    get("reference-records").replaceChildren(...data.records.map(referenceRecord));
    const revision = data.catalog_revision || data.revision;
    get("reference-revision").textContent = revision ? "资料版本 " + revision : "";
    get("reference-example-caption").textContent = label(data.example?.caption, "");
    if (data.example?.target) get("reference-fit-plot").alt = data.example.target + " 的实测谱与三组拟合曲线";
    const notes = get("reference-notes");
    notes.replaceChildren(...(data.notes || []).map(note => node("li", note)));
    notes.hidden = !notes.childElementCount;

    for (const plot of pane.querySelectorAll("[data-reference-asset]")) {
      plot.src = assets + plot.dataset.referenceAsset;
    }
    sample.replaceChildren(...data.targets.map(item => new Option(item.id, item.id)));
    group.replaceChildren(...data.groups.map(item => new Option(item.label, item.id)));
    syncSelection();

    get("reference-results").hidden = false;
    get("reference-source-content").hidden = false;
    get("reference-selected-shortcut").hidden = false;
    status.hidden = true;
    sample.disabled = false;
    group.disabled = false;
    open.disabled = false;
    const anchor = get(location.hash.slice(1));
    if (anchor?.classList.contains("reference-anchor")) {
      requestAnimationFrame(() => anchor.scrollIntoView({block: "start"}));
    }
  }

  async function loadLibrary() {
    if (pane.hidden || library || loading) return;
    loading = true;
    retry.hidden = true;
    status.textContent = "正在读取参考谱与归档结果…";
    try {
      const response = await fetch(api, {headers: {Accept: "application/json"}});
      if (!response.ok) throw new Error("Reference library unavailable");
      const data = await response.json();
      if (!data.summary || !data.targets?.length || !data.groups?.length ||
          !Array.isArray(data.records) || !Array.isArray(data.comparisons) || !Array.isArray(data.rows)) {
        throw new Error("Invalid reference library");
      }
      library = data;
      renderLibrary(data);
    } catch {
      library = undefined;
      status.textContent = "参考谱库暂时无法读取。";
      retry.hidden = false;
    } finally {
      loading = false;
    }
  }

  async function openWorkbench(event) {
    event.preventDefault();
    if (!library || opening || !sample.value || !group.value) return;
    opening = true;
    const targetId = sample.value;
    const branchId = group.value;
    persistSelection();
    sample.disabled = true;
    group.disabled = true;
    open.disabled = true;
    openStatus.textContent = "正在准备这组参考的工作台项目…";
    try {
      const request = api + "/" + encodeURIComponent(targetId) + "/open?" + new URLSearchParams({group: branchId});
      const response = await fetch(request, {method: "POST", headers: {Accept: "application/json"}});
      if (!response.ok) throw new Error("Project request failed");
      const receipt = await response.json();
      const target = new URL(receipt.url, location.origin);
      const projects = target.searchParams.getAll("project");
      if (target.origin !== location.origin || target.pathname !== "/auto" || target.username || target.password ||
          typeof receipt.project_id !== "string" || !receipt.project_id || projects.length !== 1 ||
          projects[0] !== receipt.project_id) {
        throw new Error("Invalid project receipt");
      }
      location.assign(target.href);
    } catch {
      opening = false;
      sample.disabled = false;
      group.disabled = false;
      open.disabled = false;
      openStatus.textContent = "工作台暂未打开，请重试。";
    }
  }

  function showPane() {
    if (pane.hidden) return;
    if (library) syncSelection();
    else loadLibrary();
  }

  sample.addEventListener("change", persistSelection);
  group.addEventListener("change", persistSelection);
  retry.addEventListener("click", loadLibrary);
  get("reference-open-form").addEventListener("submit", openWorkbench);
  window.addEventListener("hashchange", showPane);
  window.addEventListener("popstate", showPane);
  showPane();
})();
