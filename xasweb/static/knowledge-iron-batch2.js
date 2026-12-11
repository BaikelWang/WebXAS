(() => {
  "use strict";
  const path = "/api/knowledge/cases/iron-oxide/blind-batch2";
  const get = id => document.getElementById(id);
  const control = get("batch2-replay");

  async function load() {
    try {
      const response = await fetch(path);
      if (!response.ok) throw new Error();
      const record = await response.json();
      get("batch2-offset").textContent = "+" + record.calibration.mean_shift_eV.toFixed(2) + " eV";
      get("batch2-comparison").textContent = record.summary.comparison;
      get("batch2-foil").textContent = record.calibration.note;
      get("batch2-note").textContent = record.summary.note;
      const table = get("batch2-rows");
      const selector = get("batch2-sample");
      for (const row of record.samples) {
        const tr = document.createElement("tr");
        for (const value of [row.id, row.matched_rms.toFixed(4), row.mixed_rms.toFixed(4), row.interpretation]) {
          const cell = document.createElement("td");
          cell.textContent = value;
          tr.append(cell);
        }
        table.append(tr);
        selector.add(new Option(row.id,row.id));
      }
      const url = new URL(location.href);
      const target = url.searchParams.get("batch2-sample");
      const branch = url.searchParams.get("batch2-reference");
      selector.value = record.samples.some(r => r.id === target) ? target : record.summary.default_sample;
      if (["matched","mixed"].includes(branch)) get("batch2-reference").value = branch;
      selector.disabled = false;
      control.disabled = false;
      get("batch2-status").hidden = true;
      get("batch2-content").hidden = false;
    } catch {
      get("batch2-status").textContent = "封存记录暂时无法读取，刷新页面可重试。";
      get("batch2-comparison").textContent = "暂时无法读取";
    }
  }

  control.addEventListener("click", async () => {
    control.disabled = true;
    get("batch2-open-status").textContent = "正在读取实测谱与铁箔校准…";
    try {
      const name = encodeURIComponent(get("batch2-sample").value);
      const mode = encodeURIComponent(get("batch2-reference").value);
      const response = await fetch(path + "/" + name + "/open?branch=" + mode, {method:"POST"});
      if (!response.ok) throw new Error();
      const receipt = await response.json();
      const url = new URL(receipt.url, location.origin);
      if (url.origin !== location.origin || url.pathname !== "/auto" || !url.searchParams.get("project")) throw new Error();
      location.assign(url.href);
    } catch {
      control.disabled = false;
      get("batch2-open-status").textContent = "工作台暂未打开，请重试。";
    }
  });

  if (location.hash.startsWith("#blind")) load();
  else window.addEventListener("hashchange", function show() {
    if (!location.hash.startsWith("#blind")) return;
    window.removeEventListener("hashchange",show);
    load();
  });
})();
