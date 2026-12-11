(() => {
  "use strict";
  const api = "/api/knowledge/cases/danoise";
  const get = id => document.getElementById(id);
  const tabs = ["read", "spectra", "results"];
  const pdf = get("position-link").href.split("#")[0];
  const positions = {
    cycling: ["§2.1.4 · 期刊第 2449 页", pdf + "#page=3", "查阅电化学循环条件，结合补充图 S1 核对充电、静置、放电和再次静置的次序。"],
    instrument: ["§2.2.1 · 期刊第 2450 页", pdf + "#page=4", "查阅色散光谱仪的采集方式。§3.1 另列采集间隔 300 s 和 3× 合并后的名义时长 900 s。"],
    figure: ["§3.1 · 图 2 · 期刊第 2451 页", pdf + "#page=5", "核对充电段的代表谱、参考谱和电位曲线。作者共测得 36 帧合并谱，并报告了充电段的线性组合拟合。"],
    supplement: ["补充信息 §1 · 图 S1", "https://doi.org/10.1039/D5JA00155B", "在论文出版页的 Supplementary information 中定位图 S1，核对完整的电位曲线。图 S9 和 S10 给出充、放电段未归一化的谱。"],
  };
  let frames;
  let preview;
  let bounds;
  let opening = false;
  let selected = 1;
  let section = "read";
  let redrawRequest;

  async function requestJson(url, options = {}) {
    const response = await fetch(url, options);
    if (!response.ok) throw new Error("HTTP " + response.status);
    return response.json();
  }

  function showSection() {
    const fragment = location.hash.slice(1);
    section = tabs.includes(fragment) ? fragment : "read";
    for (const id of tabs) {
      get(id).hidden = id !== section;
      const link = document.querySelector('[data-tab="' + id + '"]');
      if (id === section) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    if (section === "spectra") scheduleDraw();
  }

  function showPosition(key) {
    const [label, url, summary] = positions[key];
    get("source-position").textContent = label;
    get("position-link").href = url;
    get("position-link").textContent = key === "supplement" ? "打开出版页 ↗" : "查看原文位置 ↗";
    get("position-summary").textContent = summary;
    for (const button of document.querySelectorAll("[data-position]")) {
      button.setAttribute("aria-pressed", String(button.dataset.position === key));
    }
  }

  function plot(canvas, settings) {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (width < 20 || height < 20) return;
    const scale = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d");
    ctx.scale(scale, scale);
    const left = 50;
    const right = width - 15;
    const top = 16;
    const bottom = height - 44;
    const x = value => left + (value - settings.xMin) / (settings.xMax - settings.xMin) * (right - left);
    const y = value => bottom - (value - settings.yMin) / (settings.yMax - settings.yMin) * (bottom - top);

    ctx.fillStyle = "#f8fbfa";
    ctx.fillRect(left, top, right - left, bottom - top);
    for (const value of settings.yTicks) {
      const p = y(value);
      ctx.strokeStyle = "#e1ebe7";
      ctx.beginPath();
      ctx.moveTo(left, p);
      ctx.lineTo(right, p);
      ctx.stroke();
      ctx.font = "11px sans-serif";
      ctx.fillStyle = "#3d5550";
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      ctx.fillText(String(value), left - 6, p);
    }
    for (const value of settings.xTicks) {
      const p = x(value);
      ctx.strokeStyle = "#e1ebe7";
      ctx.beginPath();
      ctx.moveTo(p, bottom);
      ctx.lineTo(p, top);
      ctx.stroke();
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillText(String(value), p, bottom + 6);
    }
    ctx.strokeStyle = "#7a928b";
    ctx.beginPath();
    ctx.moveTo(left, top);
    ctx.lineTo(left, bottom);
    ctx.lineTo(right, bottom);
    ctx.stroke();

    ctx.save();
    ctx.beginPath();
    ctx.rect(left, top, right - left, bottom - top);
    ctx.clip();
    for (const value of settings.markers || []) {
      ctx.beginPath();
      ctx.setLineDash([3, 3]);
      ctx.strokeStyle = "#7f9a93";
      ctx.moveTo(x(value), top);
      ctx.lineTo(x(value), bottom);
      ctx.stroke();
    }
    ctx.setLineDash([]);
    for (const line of settings.lines) {
      ctx.strokeStyle = line.color;
      ctx.lineWidth = line.width;
      ctx.beginPath();
      settings.xValues.forEach((value, index) => {
        const px = x(value);
        const py = y(line.values[index]);
        if (index === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.stroke();
    }
    ctx.restore();

    ctx.font = "12px sans-serif";
    ctx.fillStyle = "#2d4540";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(settings.xLabel, (left + right) / 2, height - 9);
    ctx.save();
    ctx.translate(13, (top + bottom) / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.fillText(settings.yLabel, 0, 0);
    ctx.restore();
  }

  function draw() {
    redrawRequest = undefined;
    if (!preview || section !== "spectra") return;
    const selectedLine = {values: preview.muQ_by_frame[selected - 1], color: "#265b8a", width: 2};
    const firstLine = {values: preview.muQ_by_frame[0], color: "#9da9a5", width: 1.3};
    plot(get("selected-spectrum"), {
      xValues: preview.energy_eV, lines: selected === 1 ? [selectedLine] : [firstLine, selectedLine],
      xLabel: "能量 (eV)", yLabel: "未归一化 μQ",
      xMin: 7080, xMax: 7230, xTicks: [7080, 7110, 7140, 7170, 7200, 7230],
      yMin: bounds[0], yMax: bounds[1], yTicks: bounds[2],
    });
    plot(get("potential"), {
      xValues: preview.potential_time_h,
      lines: [{values: preview.potential_V, color: "#1c7768", width: 2}],
      xLabel: "电化学日志 (h)", yLabel: "电位 (V)",
      xMin: 0, xMax: 16.3, xTicks: [0, 4, 8, 12, 16],
      yMin: 2.35, yMax: 4.32, yTicks: [2.5, 3, 3.5, 4],
      markers: frames.assignments.slice(1).map(stage => stage.log_first_s / 3600),
    });
  }

  function scheduleDraw() {
    if (redrawRequest === undefined) redrawRequest = requestAnimationFrame(draw);
  }

  function selectFrame(index) {
    if (!frames) return;
    selected = index;
    const frame = frames.frames[index - 1];
    get("frame-select").value = String(index);
    get("frame-select").setAttribute("aria-valuetext", frame.source_column + "，" + frame.state_label);
    get("frame-number").value = frame.source_column + " / 65";
    let text = "作者状态：" + frame.state_label + "。名义时间窗 " + frame.time_start_s + "–"
      + frame.time_end_s + " s，中心 " + frame.time_mid_s + " s。";
    if (frame.missing_energies_eV.length) {
      text += " " + frame.missing_energies_eV.join("、") + " eV 缺值（预览能区以外）。";
    }
    if (frame.nominal_window_overflows_author_stage) text += " 此名义窗超出对应电化学日志段界。";
    get("frame-description").textContent = text;
    get("selected-spectrum").setAttribute("aria-label", "第 " + frame.source_column + " 帧与第 01 帧的实测谱，横轴为能量，纵轴为未归一化吸收");
    for (const row of get("stage-rows").children) {
      row.toggleAttribute("data-current", row.dataset.state === frame.state);
    }
    for (const button of document.querySelectorAll("[data-frame]")) {
      button.setAttribute("aria-pressed", String(Number(button.dataset.frame) === index));
    }
    scheduleDraw();
  }

  async function loadData() {
    const status = get("data-status");
    status.hidden = false;
    status.textContent = "正在读取作者谱帧和实测电位…";
    get("data-retry").hidden = true;
    try {
      const [caseRecord, loadedFrames, loadedPreview] = await Promise.all([
        requestJson(api),
        requestJson(api + "/assets/frames.json"),
        requestJson(api + "/assets/spectra-preview.json"),
      ]);
      if (caseRecord.id !== "danoise" || loadedFrames.frames?.length !== 65
          || loadedPreview.muQ_by_frame?.length !== 65 || !loadedPreview.potential_time_s?.length) {
        throw new Error("Invalid DANOISE data");
      }
      frames = loadedFrames;
      preview = loadedPreview;
      preview.potential_time_h = preview.potential_time_s.map(value => value / 3600);
      const values = preview.muQ_by_frame.flat();
      const min = Math.floor(Math.min(...values) * 2) / 2;
      const max = Math.ceil(Math.max(...values) * 2) / 2;
      const ticks = [];
      for (let value = Math.ceil(min * 2) / 2; value <= max; value += 0.5) ticks.push(value);
      bounds = [min, max, ticks];
      Array.from(get("stage-rows").children).forEach((row, index) => {
        row.dataset.state = frames.assignments[index].state;
      });
      selectFrame(selected);
      for (const button of document.querySelectorAll("[data-frame]")) button.disabled = false;
      get("frame-select").disabled = false;
      get("workbench").disabled = opening;
      status.hidden = true;
    } catch {
      status.textContent = "暂时无法读取专题数据。";
      get("frame-description").textContent = "谱帧和曲线暂不可用。";
      get("data-retry").hidden = false;
    }
  }

  async function openWorkbench() {
    if (!frames || opening) return;
    opening = true;
    get("workbench").disabled = true;
    get("launch-status").textContent = "正在为 65 帧实测谱准备工作台项目…";
    try {
      const result = await requestJson(api + "/series/open", {
        method: "POST", headers: {Accept: "application/json", "Content-Type": "application/json"}, body: "{}",
      });
      const target = new URL(result.workbench_url, location.origin);
      if (target.origin !== location.origin || target.pathname !== "/auto" || !target.searchParams.get("project")) {
        throw new Error("Invalid workbench URL");
      }
      location.assign(target.href);
    } catch {
      opening = false;
      get("workbench").disabled = false;
      get("launch-status").textContent = "未能打开工作台。请再次点击。";
    }
  }

  for (const button of document.querySelectorAll("[data-position]")) {
    button.addEventListener("click", () => showPosition(button.dataset.position));
  }
  for (const button of document.querySelectorAll("[data-frame]")) {
    button.addEventListener("click", () => selectFrame(Number(button.dataset.frame)));
  }
  get("frame-select").addEventListener("input", event => selectFrame(Number(event.target.value)));
  get("data-retry").addEventListener("click", loadData);
  get("workbench").addEventListener("click", openWorkbench);
  window.addEventListener("hashchange", showSection);
  window.addEventListener("resize", scheduleDraw);
  showSection();
  loadData();
})();
