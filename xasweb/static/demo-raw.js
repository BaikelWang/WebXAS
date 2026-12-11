/* Run the fixed ZnSe teaching recipe through the normal upload, processing and fit APIs. */
(() => {
  'use strict';
  const rawBase = '/api/demos/znse/raw';
  const delay = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));

  async function response(url, options) {
    const res = await fetch(url, options);
    if (!res.ok) {
      const payload = await res.json().catch(() => ({}));
      const detail = payload.detail ?? payload.error ?? payload.message;
      const message = typeof detail === 'string' ? detail : detail?.message;
      throw new Error(message || ('请求失败（HTTP ' + res.status + '）'));
    }
    return res;
  }
  async function get(url) { return (await response(url)).json(); }
  async function send(url, method, body) {
    return (await response(url, {
      method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
    })).json();
  }
  async function inputBlob(key) { return (await response(rawBase + '/inputs/' + key)).blob(); }
  async function upload(url, field, bytes, name) {
    const form = new FormData();
    form.append(field, bytes, name);
    return (await response(url, {method: 'POST', body: form})).json();
  }
  async function finish(project, submitted, operation, onJob, commit = false) {
    const path = '/api/pro/projects/' + project + '/jobs/' + submitted.job_id;
    const cancel = () => response(path + '/cancel', {method: 'POST'});
    onJob({project_id: project, job_id: submitted.job_id, operation, state: 'queued', cancel});
    try {
      const deadline = Date.now() + 630000;
      while (Date.now() < deadline) {
        const job = await get(path);
        if (job.state === 'succeeded') {
          return commit ? (await response(path + '/commit', {method: 'POST'})).json() : get(path + '/result');
        }
        if (!['running', 'queued'].includes(job.state)) {
          throw new Error(job.error?.message || (operation + '任务已结束（' + job.state + '）。'));
        }
        await delay(500);
      }
      throw new Error(operation + '等待超时。可在本次工程查看任务记录。');
    } finally {
      onJob(null);
    }
  }

  window.runRawZnSe = async function runRawZnSe({onProgress = () => {}, onJob = () => {}} = {}) {
    onProgress('读取 Larch 2026.3.1 的 Zn K 边实测透射计数与 FEFF 路径。');
    const [recipe, spectrum, path] = await Promise.all([
      get(rawBase + '/recipe'), inputBlob('spectrum'), inputBlob('path')
    ]);
    let p = await send('/api/pro/projects', 'POST', {title: 'ZnSe · 从原始计数复算'});
    const url = '/auto?project=' + encodeURIComponent(p.id);
    const pro = '/api/pro/projects/' + p.id;
    const auto = '/api/auto/projects/' + p.id;
    const submit = (route, data) => send(route, 'POST', {expected_revision: p.revision, ...data});
    try {
      onProgress('向新工程上传原始计数，按能量、I₀ 和 I₁ 列计算 ln(I₀/I₁)。');
      p = await upload(pro + '/datasets?expected_revision=' + p.revision, 'file', spectrum, recipe.inputs.spectrum.url.split('/').pop());
      const [ds] = p.datasets;
      if (ds.raw_file?.sha256 !== recipe.inputs.spectrum.sha256) throw new Error('上传后原始谱的 SHA-256 校验失败。');
      ds.element = 'Zn';
      ds.edge = 'K';
      ds.mapping = recipe.mapping;
      Object.assign(ds.metadata, {
        mapping_confirmed: true, element_edge_confirmed: true, identity_confirmed: true,
        source_url: recipe.inputs.spectrum.url, mapping_evidence: recipe.mapping_basis
      });
      p = await send(pro + '/datasets/' + ds.id, 'PATCH', {expected_revision: p.revision, dataset: ds});
      onProgress('归一化与 AUTOBK 背景扣除。归一化 E₀ 为 9663.75 eV，AUTOBK 起始能量为 9666.0 eV。');
      p = await finish(p.id, await submit(pro + '/processing', {dataset_id: ds.id, parameters: recipe.processing}), '预处理', onJob, true);
      const pp = p.processing.at(-1);
      const params = new URLSearchParams({expected_revision: p.revision, element: 'Zn', edge: 'K', absorber_site: 'zn_site'});
      onProgress('上传 Zn–Se 教学散射路径，绑定本次处理结果和已核验的拟合窗口。');
      p = await upload(pro + '/paths?' + params, 'files', path, recipe.inputs.path.url.split('/').pop());
      const feff = p.paths.at(-1);
      if (feff.source_file?.sha256 !== recipe.inputs.path.sha256) throw new Error('上传后 FEFF 路径的 SHA-256 校验失败。');
      const model = recipe.model;
      const [binding] = model.bindings;
      Object.assign(binding, {dataset_id: ds.id, processing_revision_id: pp.id, noise: pp.noise});
      binding.paths[0].path_id = feff.id;
      p = await submit(pro + '/models', {model});
      const intent = {task: 'exafs', dataset_ids: [ds.id], model_id: model.id, use_existing_processing: true,
        requested_operations: ['structural_fit'], fit: {max_starts: 1}};
      const plan = await submit(auto + '/preflight', {intent});
      const blockers = plan.questions.filter(q => q.blocking);
      if (blockers.length) throw new Error(blockers.map(q => q.message || q.code).join('；'));
      onProgress('执行单路径 EXAFS 拟合，计算 Zn–Se 距离与配方复现差值。');
      const workflow = await finish(p.id, await submit(auto + '/workflows', {
        intent: plan.effective_intent, plan_fingerprint: plan.plan_fingerprint
      }), '结构拟合', onJob);
      if (workflow.state !== 'succeeded') throw new Error('结构拟合未完成。');
      p = await get(pro);
      const run = p.runs.find(r => r.id === workflow.fit_run_ids[0]);
      const delta = run?.result?.parameters?.find(q => q.id === 'del_r')?.value;
      if (!run?.result?.converged || !Number.isFinite(delta) || !Number.isFinite(feff.reff)) {
        throw new Error('未得到收敛的 Zn–Se 距离参数。');
      }
      const distance = feff.reff + delta;
      const difference = Math.abs(distance - recipe.expected_distance_A);
      const passed = difference <= recipe.replay_tolerance_A;
      onProgress('生成本次计算的 XANES、χ(k)、傅里叶变换、拟合及残差图。');
      const delivery = await finish(p.id, await submit(auto + '/deliveries', {
        workflow_id: workflow.id, presentation: 'individual', figure_families: ['F02', 'F04', 'F05', 'F07'],
        style: {profile: 'nature', layout: 'single', dpi: 300, linewidth: 0.75}
      }), '生成图件', onJob);
      const listing = await get(auto + '/deliveries/' + delivery.id + '/figures');
      if (listing.workflow_id !== workflow.id || listing.figures.length !== 8) {
        throw new Error('本次流程预期的 8 张图尚未完整生成。');
      }
      return {url, distance, difference, passed, figures: listing.figures.length,
        project_id: p.id, workflow_id: workflow.id, delivery_id: delivery.id};
    } catch (error) {
      error.projectUrl = url;
      throw error;
    }
  };
})();
