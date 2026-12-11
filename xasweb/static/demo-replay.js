/* Recompute one native workflow and compare its new delivery to the immutable demo. */
(() => {
  'use strict';

  async function request(url, data, signal) {
    const options = {signal, cache: 'no-store'};
    if (data !== undefined) Object.assign(options, {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)
    });
    const response = await fetch(url, options);
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      const detail = typeof error.detail === 'string' ? error.detail : '';
      throw new Error(error.message || detail || '请求失败（HTTP ' + response.status + '）');
    }
    return response.json();
  }

  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const stopMessage = {
    failed: '计算失败', cancelled: '已取消复算', timed_out: '计算超时', interrupted: '计算已中断'
  };

  async function waitForJob(project, job, label, {onProgress, onJob, signal}) {
    const url = '/api/pro/projects/' + encodeURIComponent(project) + '/jobs/' + encodeURIComponent(job.job_id);
    let cancelling;
    async function cancel() {
      cancelling ||= request(url + '/cancel', {});
      return cancelling;
    }
    const onAbort = () => { cancel().catch(() => {}); };
    signal?.addEventListener('abort', onAbort, {once:true});
    try {
      onJob?.({...job, project_id:project, cancel});
      if (signal?.aborted) onAbort();
      for (;;) {
        const state = await request(url, undefined, signal);
        const progress = state.heartbeat?.progress;
        const percent = Number.isFinite(progress) ? ' ' + Math.round(100 * progress) + '%' : '';
        onProgress?.(label + (state.state === 'queued' ? ' · 等待计算' : percent));
        if (state.state === 'succeeded') return await request(url + '/result', undefined, signal);
        if (Object.hasOwn(stopMessage, state.state)) throw new Error(state.error?.message || stopMessage[state.state]);
        await sleep(600);
      }
    } finally {
      signal?.removeEventListener('abort', onAbort);
      onJob?.(null);
    }
  }

  window.replayDemo = async function replayDemo(id, opened, {onProgress, onJob, signal} = {}) {
    const pid = opened.project_id;
    const demoUrl = '/api/demos/' + encodeURIComponent(id);
    const nativeUrl = '/api/auto/projects/' + encodeURIComponent(pid);
    const callbacks = {onProgress, onJob, signal};
    onProgress?.('核对演示模板与冻结的分析条件…');
    const plan = await request(demoUrl + '/replay-plan?project_id=' + encodeURIComponent(pid), undefined, signal);
    if (plan.workflow_id !== opened.workflow_id || plan.delivery_id !== opened.delivery_id)
      throw new Error('打开的工作流与演示基准不一致。');
    const preflight = await request(nativeUrl + '/preflight', {
      expected_revision:plan.expected_revision, intent:plan.intent
    }, signal);
    const blocking = preflight.questions.filter(question => question.blocking);
    if (blocking.length) throw new Error(blocking.map(q => q.message).join('；'));
    onProgress?.('使用冻结处理谱运行分析…');
    const workflowJob = await request(nativeUrl + '/workflows', {
      expected_revision:plan.expected_revision, intent:preflight.effective_intent,
      plan_fingerprint:preflight.plan_fingerprint
    }, signal);
    const workflow = await waitForJob(pid, workflowJob, '复算分析', callbacks);
    if (workflow.state !== 'succeeded') {
      const issues = (workflow.issues || []).map(issue => issue.message).filter(Boolean);
      throw new Error(issues.join('；') || '工作流未完整成功，状态为 ' + workflow.state);
    }

    const processing = workflow.steps.filter(s => s.stage === 'processing' && s.state === 'succeeded');
    const pair = plan.difference_datasets.map(dataset => {
      const matches = processing.filter(s => s.dataset_id === dataset && workflow.processing_ids.includes(s.processing_id));
      if (matches.length !== 1) throw new Error('差谱操作数未绑定到唯一的本次处理版本。');
      return matches[0].processing_id;
    });
    onProgress?.('按原来的图族与样式生成新图件…');
    const deliveryJob = await request(nativeUrl + '/deliveries', {
      expected_revision:plan.expected_revision + 1, workflow_id:workflow.id, style:plan.style,
      presentation:plan.presentation, figure_families:plan.figure_families, difference_pair:pair.length ? pair : null
    }, signal);
    const delivery = await waitForJob(pid, deliveryJob, '生成图件', callbacks);
    onProgress?.('逐图核对坐标、科学数组、拟合参数及来源…');
    const comparison = await request(demoUrl + '/compare', {
      project_id:pid, workflow_id:workflow.id, delivery_id:delivery.id
    }, signal);
    const url = new URL(opened.url, location.origin);
    url.searchParams.set('project',pid);
    url.searchParams.set('workflow',workflow.id);
    url.searchParams.set('delivery',delivery.id);
    return {url:url.pathname + url.search + url.hash, project_id:pid, workflow_id:workflow.id,
            delivery_id:delivery.id, comparison};
  };
})();
