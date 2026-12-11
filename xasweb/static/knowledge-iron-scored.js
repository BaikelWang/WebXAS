(() => {
  "use strict";
  const path = "/api/knowledge/cases/iron-oxide/blind-batch3";
  const get = id => document.getElementById(id);
  const control = get("batch3-replay");
  const decisions = {detected:"检出", below_threshold:"低于阈值", abstained:"暂不判定"};

  async function load() {
    try {
      const response = await fetch(path);
      if (!response.ok) throw new Error();
      const data = await response.json();
      const s = data.summary;
      get("batch3-targets").textContent = s.target_count;
      get("batch3-eligible").textContent = s.eligible_positive + " 例";
      get("batch3-score").textContent = s.detected + " / " + s.eligible_positive;
      get("batch3-comparison").textContent = s.comparison;
      get("batch3-outcome").textContent = s.note;
      get("batch3-xrd-caption").textContent = data.example.xrd_caption;
      get("batch3-fit-caption").textContent = data.example.fit_caption;
      if (data.article_url) {
        get("batch3-paper").href = data.article_url;
        get("batch3-publication").hidden = false;
      }
      const selector = get("batch3-sample");
      const current = new URL(location.href).searchParams.get("batch3-sample");
      for (const row of data.samples) {
        selector.add(new Option(row.id,row.id));
      }
      selector.value = data.samples.some(row => row.id === current) ? current : data.example.target;
      for (const row of data.positives) {
        const tr = document.createElement("tr");
        const details = [row.target,row.phase,decisions[row.call],row.coefficient == null ? "—" : row.coefficient.toFixed(3)];
        for (const value of details) {
          const cell = document.createElement("td");
          cell.textContent = value;
          tr.append(cell);
        }
        get("batch3-rows").append(tr);
      }
      selector.disabled = false;
      control.disabled = false;
      get("batch3-status").hidden = true;
      get("batch3-content").hidden = false;
    } catch {
      get("batch3-comparison").textContent = "暂时无法读取";
      get("batch3-status").textContent = "封存记录暂时无法读取，刷新页面可重试。";
    }
  }

  control.addEventListener("click", async () => {
    control.disabled = true;
    get("batch3-open-status").textContent = "正载入实测盲样和五条参考谱…";
    try {
      const target = encodeURIComponent(get("batch3-sample").value);
      const response = await fetch(path + "/" + target + "/open", {method:"POST"});
      if (!response.ok) throw new Error();
      const reply = await response.json();
      const url = new URL(reply.url, location.origin);
      if (url.origin !== location.origin || url.pathname !== "/auto" || !url.searchParams.get("project")) throw new Error();
      location.assign(url.href);
    } catch {
      control.disabled = false;
      get("batch3-open-status").textContent = "工作台暂未打开，请重试。";
    }
  });

  if (location.hash.startsWith("#blind")) load();
  else window.addEventListener("hashchange", function show() {
    if (!location.hash.startsWith("#blind")) return;
    window.removeEventListener("hashchange",show);
    load();
  });
})();
