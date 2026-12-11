(() => {
  "use strict";
  const root = "/api/knowledge/cases/iron-oxide/ore-holdout";
  const get = id => document.getElementById(id);
  const panel = get("ore-holdout");
  const form = get("ore-holdout-form");
  const session = get("ore-session");
  const open = form.querySelector("button");
  const status = get("ore-holdout-status");
  const armLabels = {same_batch: "同批", cross_raw: "跨光源原能轴", cross_foil: "跨光源铁参照配准"};
  let data;
  let loading = false;

  function message(text) {
    status.textContent = text;
    status.hidden = !text;
  }

  function link(url, label, download = false) {
    const element = document.createElement("a");
    element.href = url;
    element.textContent = label;
    if (download) element.download = "";
    return element;
  }

  function render() {
    const id = session.value;
    const spec = data.sessions[id];
    const score = data.comparison.find(row => row.session === id && row.arm === "same_batch");
    const status = score.abstained
      ? "两类相均暂不判定。有符号诊断要求磁铁矿系数为 " + spec.signed_magnetite_coefficient.toFixed(4) + "，超出非负参比组合可表达的谱形。"
      : "赤铁矿与铁尖晶石均达到检出判据。";
    get("ore-holdout-finding").textContent =
      spec.year + " · " + spec.step_eV + " eV 采样 · " + spec.reference_ids.length + " 条同批参考。"
      + status + " 同批拟合 RMS " + spec.rms.toFixed(5) + "。";
    const figures = ["fit", "residual"].map((kind, index) => {
      const caption = index === 0 ? "同批参考拟合" : "残差（实验谱减拟合谱）";
      const figure = document.createElement("figure");
      figure.className = "reference-overlay";
      const image = document.createElement("img");
      image.src = root + "/download/" + id + "-" + kind + ".png";
      image.alt = spec.year + " 年天然铁矿" + caption;
      image.loading = "lazy";
      image.width = 1121;
      image.height = 718;
      const zoom = link(image.src, "");
      zoom.target = "_blank";
      zoom.rel = "noopener";
      zoom.append(image);
      const figcaption = document.createElement("figcaption");
      figcaption.textContent = caption;
      const downloads = document.createElement("p");
      downloads.className = "inline-links reference-downloads";
      downloads.append(link(root + "/download/" + id + "-" + kind + ".pdf", "图件 PDF", true));
      if (index === 0) downloads.append(link(root + "/download/" + id + "-fit-data.csv", "曲线与残差 CSV", true));
      figure.append(zoom, figcaption, downloads);
      return figure;
    });
    get("ore-holdout-figures").replaceChildren(...figures);
  }

  function rowCells(row) {
    const output = document.createElement("tr");
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = data.sessions[row.session].year + " · " + data.sessions[row.session].role;
    output.append(heading);
    for (const value of [armLabels[row.arm], row.detected, row.missed, row.abstained, row.rms.toFixed(5)]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      output.append(cell);
    }
    return output;
  }

  async function show() {
    if (panel.closest("[hidden]") || loading || data) return;
    loading = true;
    try {
      const response = await fetch(root);
      if (!response.ok) throw Error("暂时无法读取复算记录。");
      data = await response.json();
      const selected = new URL(location.href).searchParams.get("ore-session");
      if (selected === "S1" || selected === "S2") session.value = selected;
      get("ore-holdout-rows").replaceChildren(...data.comparison.map(rowCells));
      render();
      session.disabled = open.disabled = false;
      message("");
    } catch (error) {
      message(error.message);
    } finally {
      loading = false;
    }
  }

  window.addEventListener("hashchange", show);
  show();
  session.addEventListener("change", () => {
    const url = new URL(location.href);
    url.searchParams.set("ore-session", session.value);
    history.replaceState(null, "", url);
    render();
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    open.disabled = session.disabled = true;
    message("正在读取原始透射计数并归一化…");
    try {
      const response = await fetch(root + "/" + session.value + "/open", {method: "POST"});
      if (!response.ok) throw Error("复算配置未能打开，请重试。");
      const project = await response.json();
      location.assign(project.workbench_url);
    } catch (error) {
      message(error.message);
      open.disabled = session.disabled = false;
    }
  });
})();
