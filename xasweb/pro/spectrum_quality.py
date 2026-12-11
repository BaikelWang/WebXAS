"""Measured-domain checks for guided absorption analysis. No alteration of source bytes."""
import numpy as np

from .projects import ProjectError

VERSION = 'measured-domain-v5-source-axis-1'
UNRESOLVED_EDGES = {'paired_edge_conflict','single_edge_unresolved'}
EDGE_AGREEMENT_EV = 6.0
# Consistent with the guided workbench's minimum span for automatic EXAFS.
MIN_AUTO_K = 5.5
EV_PER_K2 = 3.80998212


def selected_rows(table, mapping):
    cols = [mapping.energy, mapping.signal]
    if mapping.mode != 'mu':
        cols.append(mapping.reference)
    if max(cols) >= table.shape[1] or len(set(cols)) != len(cols):
        raise ProjectError('invalid_mapping', '请核对能量列和探测通道。')
    return np.isfinite(table[:, cols]).all(axis=1)


def signal_extent(energy, signal, e0):
    """Look for sustained loss of the post-edge step or a contiguous acquisition gap.

    Block medians suppress individual spikes. The robust derivative scatter is
    measured in units of the observed near-edge step, never detector counts.
    Only severe, consecutive intervals shorten the automatic working domain.
    """
    pre = signal[(energy >= e0-35) & (energy <= e0-6)]
    post = signal[(energy >= e0+8) & (energy <= e0+28)]
    if min(len(pre), len(post)) < 4:
        return None
    base = np.median(pre)
    step = np.median(post) - base
    if step <= 10*np.finfo(float).eps*max(1.0, abs(base)):
        return None
    origin = e0 + 28
    # Keep sufficient native points per block on oversampled and coarse scans.
    sample = energy[(energy >= e0+6) & (energy <= e0+110)]
    width = max(12., 6.*np.median(np.diff(sample))) if len(sample)>2 else 12.
    start = None
    detected = None
    bad = 0
    for lo in np.arange(origin, energy[-1]-width, width):
        seg = (signal[(energy >= lo) & (energy < lo+width)]-base)/step
        if len(seg)<4:
            start, bad = None, 0
            continue
        center = float(np.median(seg))
        diff = np.diff(seg)
        noise = 1.4826*np.median(abs(diff-np.median(diff)))/np.sqrt(2)
        # Loss of the established step with respect to the local pre-edge
        # baseline; very slow background decay alone must not trigger this.
        previous = signal[(energy >= lo-2*width) & (energy < lo)]
        abrupt = len(previous)>=4 and (np.median(previous)-base)/step-center > .38
        degraded = (center < .22 and (bad or abrupt)) or noise > .30
        if degraded:
            start = float(lo) if start is None else start
            bad += 1
            if bad >= 2:
                detected=(start,'unstable_postedge')
                break
        else:
            start, bad = None, 0
    # A gradual but sustained collapse can cross the pre-edge level long after
    # intensity becomes unreliable. Test for a change from a plateau to a
    # persistent falling slope. The E^-3 slope is a conservative scale for
    # a smooth photoelectric continuum, not a calibration model.
    medians=[]
    for lo in np.arange(origin,energy[-1]-width,width):
        seg=signal[(energy>=lo)&(energy<lo+width)]
        medians.append(float(np.median(seg)) if len(seg)>=4 else np.nan)
    centers=origin+(np.arange(len(medians))+.5)*width
    levels=np.asarray(medians)
    for i in range(3,len(levels)-6):
        if detected and centers[i]>=detected[0]:
            break
        left=levels[i-3:i+1]; right=levels[i:i+7]
        if not np.isfinite(np.r_[left,right]).all():
            continue
        down=-np.diff(right)/width
        before=float(np.median(-np.diff(left)/width))
        slope=float(np.median(down))
        continuum=3*abs(right[0])/centers[i]
        # Require loss of at least a third of an edge jump, consistent slope
        # over six successive windows, and acceleration from the local baseline.
        if (np.count_nonzero(down>0)>=5 and right[0]-right[-1]>.33*step
                and slope>max(2*continuum,2*max(0.,before),.003*step)
                and down[0]>max(continuum,.0015*step)):
            return float(centers[i]), 'sustained_rolloff'
    return detected


def domain(energy, mu, e0, next_limit=None):
    mask = np.ones(len(energy), dtype=bool) if next_limit is None else energy < next_limit
    x, y = energy[mask], mu[mask]
    if not len(x):
        return None, 'no_coverage'
    end, reason = float(x[-1]), 'coverage'
    gaps = np.diff(x)
    # Detect a hole in measured support only when both its absolute and
    # relative size exceed ordinary native sampling in its neighbourhood.
    for i in np.flatnonzero((gaps > 20) & (x[:-1] > e0+15)):
        near = gaps[max(0,i-6):i]
        if len(near)>=3 and gaps[i] > 8*np.median(near):
            end, reason = float(x[i]), 'sampling_gap'
            break
    cutoff = signal_extent(x[x<=end],y[x<=end],e0)
    if cutoff is not None and cutoff[0] < end:
        end, reason = cutoff
    return end, reason


WIDE_EXAFS_UNSUPPORTED = {'sustained_rolloff', 'control_divergence', 'control_inconclusive'}
NO_CONTROL = {'status': 'not_provided', 'summary': '未配对同材料实测对照；单谱的能区与采样检查无法排除缓慢的几何形变。'}


def _local_level(x, y, lo, hi):
    """Require measured support across the bin; never interpolate over holes."""
    values = y[(x >= lo) & (x < hi)]
    coordinates = x[(x >= lo) & (x < hi)]
    if len(values) < 4 or np.max(np.diff(np.r_[lo, coordinates, hi])) > .42*(hi-lo):
        return None
    center = float(np.median(values))
    # Scatter is descriptive, not an independent-point standard error.
    return center, float(1.4826*np.median(abs(values-center)))


def compare_postedge(x, y, rx, ry, e0, reference_e0, end):
    """Compare sustained changes in measured post-edge levels on a common axis.

    Medians are descriptive bins. Different thickness, background, chemistry,
    and detector response can also alter this difference. There is no
    calibration, geometric correction, hypothesis-test p-value, or fitted cutoff.
    """
    result = {'status':'inconclusive', 'profile_rows':[], 'cutoff_eV':None,
              'threshold_step':None, 'window_eV':None, 'reference_e0_eV':float(reference_e0),
              'edge_difference_eV':float(e0-reference_e0),
              'summary':'能量、阶跃或连续的共同后边测点不足，无法核实对照。'}
    if abs(e0-reference_e0)>EDGE_AGREEMENT_EV:
        result['summary']='两条原始能量轴的估计边位相差超过 6 eV；请核对能标和样品状态。'
        return result
    axes = [(x,y),(rx,ry)]
    scales=[]
    for energy,signal in axes:
        before=_local_level(energy,signal,e0-42,e0-8)
        after=_local_level(energy,signal,e0+18,e0+42)
        if before is None or after is None:
            return result
        jump=after[0]-before[0]
        if jump <= max(1.e-10*max(abs(before[0]),abs(after[0]),1.0),
                       .75*max(before[1],after[1])):
            return result
        scales.append((before[0],jump))
    result['local_edge_steps']=[float(jump) for _,jump in scales]
    # Bin widths adapt to native sampling, capped to keep the onset localized.
    spacings=[]
    for energy,_ in axes:
        measured=energy[(energy>=e0+20)&(energy<=min(end,e0+280))]
        if len(measured)<12:
            return result
        spacings.append(np.median(np.diff(measured)))
    width=max(20.,6.*max(spacings))
    if width>50.:
        return result
    first=e0+42.
    common_end=min(end,x[-1],rx[-1])
    result['bin_width_eV']=float(width)
    result['window_eV']=[float(first),float(common_end)] if common_end>first else None
    rows=result['profile_rows']
    scatter=[]
    for lo in np.arange(first,common_end-width+1.e-8,width):
        levels=[_local_level(energy,signal,lo,lo+width) for energy,signal in axes]
        if any(level is None for level in levels):
            break
        rel=[(level[0]-base)/jump for level,(base,jump) in zip(levels,scales)]
        rows.append([float(lo+width/2),float(rel[0]),float(rel[1]),float(rel[0]-rel[1])])
        scatter.append(float(np.hypot(*[level[1]/jump for level,(_,jump) in zip(levels,scales)])))
    if rows:
        result['window_eV'][1]=rows[-1][0]+width/2
    if len(rows)<7:
        return result
    diff=np.asarray(rows)[:,3]
    anchor=float(np.median(diff[:3]))
    threshold=max(.30,4*1.4826*float(np.median(abs(diff[:3]-anchor))))
    result.update(anchor_difference_step=anchor,threshold_step=threshold,
                  max_loss_step=float(np.max(anchor-diff)),
                  required_consecutive_bins=4,
                  summary='共同实测窗中未检出持续的相对衰减；此检查不验证高 k 信噪比或结构参数。')
    for i in range(3,len(rows)-3):
        # Four adjacent measured blocks must each exceed both the practical
        # threshold and the local within-bin scatter on the two curves.
        loss=anchor-diff[i:i+4]
        if np.all(loss>np.maximum(threshold,1.5*np.array(scatter[i:i+4]))):
            result.update(status='divergent',cutoff_eV=float(rows[i][0]-width/2),
                          summary='边后样品与对照的差值相对起始能段持续下降，默认宽窗 EXAFS 已停用；制样、背景、能标和探测差异均可造成偏离。')
            return result
    result['status']='no_sustained_divergence'
    return result


def _remote_transition(native_x, signal, local_range, failed_origin):
    """Look for a spatially separate source feature solely to inform operator review."""
    from .auto_processing import finite_find_e0
    from .single_edge import check_single_edge
    try:
        candidate,_=finite_find_e0(native_x,signal,full_energy=native_x)
    except (ValueError,RuntimeError):
        return None
    # Require the full +/-65 eV shape-check window to be outside the local
    # identity search. A neighbouring white line is not a separate clue.
    lo,hi=local_range
    if candidate+65.>=lo and candidate-65.<=hi:
        return None
    check=check_single_edge(native_x,signal,candidate)
    if check['status']!='supported':
        return None
    return {'energy_eV':float(candidate),
            'delta_from_declared_candidate_eV':None if failed_origin is None else float(candidate-failed_origin),
            'local_search_range_eV':[float(lo),float(hi)],'peak_eV':check['peak_eV'],
            'positive_step_windows':check['positive_step_windows'],'checked_window_eV':check['window_eV'],
            'label':'原能标上的另一处持续跃迁','source_axis':'native measured coordinate in eV',
            'summary':f'整条原谱在约 {candidate:.2f} eV 有另一个可分辨的持续跃迁。请核查原文件能标、测量元素及同期标样。该线索未用于处理。',
            'applied_to_processing':False}


def single_origin_check(dataset, new_origin, conditions, x, y, shift, explicit_origin, search_range=None):
    from .single_edge import check_single_edge
    native_x=x-shift
    requested=None if new_origin is None else new_origin-shift
    check=check_single_edge(native_x,y,requested)
    check['origin_role']='processing candidate on the native supplied energy axis'
    # A number entered in the workbench does not establish the location of an
    # edge. Check the unmodified measurement as well when its search conditions
    # changed. Both curves in this diagnostic are the same single observation.
    has_search_override=(conditions.get('edge_search_center_eV') is not None or
                         dataset.metadata.get('edge_search_center_eV') is not None)
    if requested is not None and (explicit_origin or shift or has_search_override):
        from .auto_processing import _edge_prior
        metadata={k:v for k,v in dataset.metadata.items() if k not in ('edge_search_center_eV','edge_search_note')}
        try:
            native_e0,_,_=_edge_prior(dataset.model_copy(update={'metadata':metadata}),native_x,y,{}, {})
        except ProjectError:
            native_e0=None
        native=check if native_e0 is not None and abs(native_e0-requested)<1.e-7 else check_single_edge(native_x,y,native_e0)
        if native['status']=='inconclusive':
            check=native.copy()
            check['origin_role']='unmodified native measurement'
        elif check['status']=='supported' and abs(native_e0-requested)>check['location_tolerance_eV']:
            check.update(status='inconclusive',reasons=['ambiguous_processing_origin'],
                         summary='给定工作起点与原始谱的独立候选相隔较远；请核查近边特征、通道与同期能标。')
        check.update(requested_candidate_native_eV=float(requested),
                     unmodified_candidate_native_eV=None if native_e0 is None else float(native_e0))
    declared=bool(dataset.element and dataset.edge)
    check['identity_status']='declared' if declared else 'unassigned'
    if check['status']=='inconclusive' and declared and search_range is not None:
        native_range=[bound-shift for bound in search_range]
        clue=_remote_transition(native_x,y,native_range,check['candidate_e0_eV'])
        if clue is not None:
            check['alternate_transition']=clue
    check['source_sha256']=dataset.raw_file.sha256
    return check


def measured_domain(store, project, dataset, conditions, x, y, e0, next_limit, shift=0., *, explicit_origin=False, search_range=None):
    """Combine the single-scan limits and an explicitly matched observation."""
    requests=conditions.get('geometry_controls',{})
    binding=requests.get(dataset.id) if isinstance(requests,dict) else None
    if binding is None:
        check=single_origin_check(dataset,e0,conditions,x,y,shift,explicit_origin,search_range)
        diagnostics=dict(NO_CONTROL,single_edge_check=check)
        if check['status']=='inconclusive':
            return None,'single_edge_unresolved',diagnostics
        end,reason=domain(x,y,e0,next_limit)
        return end,reason,diagnostics
    from .auto_processing import _edge_prior, _raw, inspect_input, resolve_input_mapping
    ref=next((r for r in project.datasets if r.id==binding['reference_dataset_id']),None)
    if ref is None:
        raise ProjectError('geometry_control_missing','几何对照未导入或已失效，请核对对照绑定。',dataset.id)
    if ref.metadata.get('mapping_confirmed') is not True:
        resolved,_,_=resolve_input_mapping(_raw(store,project.id,ref),ref)
        ref=ref.model_copy(update={'mapping':resolved})
    rx,ry=inspect_input(store,project.id,ref,allow_missing=True)
    # Evaluate the unshifted measured profiles before any single-spectrum mask or
    # manually requested processing E0. A stale/incorrect origin can put a
    # high-energy cutoff before the actual absorption edge.
    def native_estimate(record,energy,signal):
        # A user prior/override can be appropriate for a later expert review.
        # It cannot itself prove agreement of these two native observations.
        metadata={k:v for k,v in record.metadata.items() if k not in ('edge_search_center_eV','edge_search_note')}
        witness=record.model_copy(update={'metadata':metadata})
        try:
            measured,_,_=_edge_prior(witness,energy,signal,{}, {})
            return float(measured),None
        except ProjectError as exc:
            return None,{'code':exc.code,'message':str(exc)}
    target_e0,sample_error=native_estimate(dataset,x-shift,y)
    re0,control_error=native_estimate(ref,rx,ry)
    origin=None if e0 is None else float(e0-shift)
    native_difference=target_e0-re0 if target_e0 is not None and re0 is not None else None
    evidence=dict(sample_dataset_id=dataset.id,reference_dataset_id=ref.id,
                  sample_source_sha256=dataset.raw_file.sha256,reference_source_sha256=ref.raw_file.sha256,
                  source_sha256=ref.raw_file.sha256,relationship=binding['relationship'],note=binding['note'],
                  sample_e0_eV=target_e0,reference_e0_eV=re0,
                  edge_difference_eV=native_difference,edge_tolerance_eV=EDGE_AGREEMENT_EV,
                  requested_origin_native_eV=origin,target_shift_eV=shift,
                  energy_axis='native unaligned comparison; reported bins in target processing coordinates')
    if native_difference is None or origin is None:
        evidence.update(status='inconclusive',edge_check='native_estimation_unavailable',sample_error=sample_error,
                        control_error=control_error,summary='原谱或对照的边位未能可靠估计。请检查同期能标、通道和吸收边覆盖。',
                        window_eV=None,cutoff_eV=None,profile_rows=[],threshold_step=None)
        return None,'paired_edge_conflict',evidence
    if abs(native_difference)>EDGE_AGREEMENT_EV or abs(origin-re0)>EDGE_AGREEMENT_EV:
        native=abs(target_e0-re0)>EDGE_AGREEMENT_EV
        text=(f'两条原始测量的估计边位相差 {abs(target_e0-re0):.2f} eV。' if native else
              f'请求的样品处理边位与对照原始估计相差 {abs(origin-re0):.2f} eV。')
        evidence.update(status='inconclusive',edge_check='native_pair_disagreement' if native else 'requested_origin_disagreement',
                        summary=text+'超出配对检查的 6 eV 容差。请核对样品与对照通道、同期标样和边位估计；当前仅展示实测曲线。',
                        window_eV=None,cutoff_eV=None,profile_rows=[],threshold_step=None)
        return None,'paired_edge_conflict',evidence
    end,reason=domain(x,y,e0,next_limit)
    if end is None:
        return end,reason,dict(evidence,status='inconclusive')
    # Compare both observations on their supplied native scales. A requested
    # shift of the target translates reported coordinates, never the fitted
    # relative position of the two observations.
    result=compare_postedge(x-shift,y,rx,ry,e0-shift,re0,end-shift)
    result.update(evidence,edge_check='within_tolerance')
    if result['window_eV']:
        result['window_eV']=[value+shift for value in result['window_eV']]
    for row in result['profile_rows']:
        row[0]+=shift
    if result['status']=='divergent':
        result['cutoff_eV']+=shift
        if result['cutoff_eV']<end:
            return result['cutoff_eV'],'control_divergence',result
    if reason in WIDE_EXAFS_UNSUPPORTED or reason=='unstable_postedge':
        return end,reason,result
    if result['status']=='inconclusive':
        # Preserve the native support boundary. A missing comparison restricts
        # interpretation, but does not manufacture a physical cutoff.
        return end,'control_inconclusive',result
    if result['window_eV'] and end-result['window_eV'][1]>=result['bin_width_eV']:
        return result['window_eV'][1],'control_overlap',result
    return end,reason,result



def assessment(dataset, x, y, e0, end, reason, dropped, original_rows, comparison=None):
    comparison=dict(comparison or NO_CONTROL)
    single=comparison.pop('single_edge_check',None)
    if reason in UNRESOLVED_EDGES:
        base={'version':VERSION, 'reason':reason, 'e0_eV':None, 'usable_max_eV':None, 'k_limit':None,
              'acquired_range_eV':[float(x[0]),float(x[-1])], 'source_sha256':dataset.raw_file.sha256,
              'source_rows':int(original_rows),'nonfinite_rows':int(dropped),'geometry_comparison':comparison}
        summary=comparison['summary']
        if single is not None:
            base.update(single_edge_check=single,edge_assignment=single['identity_status'],acquired_range_eV=single['acquired_range_eV'])
            summary=single['summary']
        return [{'dataset_id':dataset.id,'scope':scope,'status':'inconclusive','summary':summary,
                 'evidence':dict(base),'action':'查看原始近边与测量记录'}
                for scope in ('near_edge','exafs')]
    usable = x[x<=end]
    cap = float(np.sqrt(max(0.,end-e0)/EV_PER_K2))
    localized = reason in ('unstable_postedge','sampling_gap','sustained_rolloff','control_divergence','control_overlap')
    base = {'version':VERSION, 'e0_eV':float(e0), 'usable_max_eV':float(end),
            'k_limit':cap, 'source_rows':int(original_rows),'nonfinite_rows':int(dropped),
            'reason':reason,'source_sha256':dataset.raw_file.sha256,
            'geometry_comparison':comparison or dict(NO_CONTROL)}
    if single is not None:
        base.update(single_edge_check=single,edge_assignment=single['identity_status'])
    if localized:
        ix = np.unique(np.linspace(0,len(x)-1,min(160,len(x)),dtype=int))
        base.update(affected_eV=[float(end),float(x[-1])],
                    overview=np.column_stack((x[ix],y[ix])).tolist())
    ok = len(usable)>=40 and end>e0+40 and usable[0]<e0
    limit = localized or dropped>0
    near = ('limited' if limit else 'usable') if ok else 'unavailable'
    near_text = ('近边可用，高能段已限制。' if localized else
                 f'可用有限测点分析近边，{dropped} 行缺失已标记。' if dropped else '近边能区有实测覆盖。') if ok else '可用能区不足以自动归一化。'
    if single is not None and single['status']=='supported' and single['identity_status']=='unassigned':
        near_text=f'原能量轴约 {single["candidate_e0_eV"]:.2f} eV 处有持续跃迁，元素和吸收边尚待确认。'+near_text
    exafs = 'unavailable' if cap < MIN_AUTO_K or not ok or reason in WIDE_EXAFS_UNSUPPORTED else 'limited' if limit else 'usable'
    ex_text = (f'高能段从约 {end:.0f} eV 起失稳或不连续。' if localized else '') + (
        f'由可用能区折算 k 上限约 {cap:.1f} Å⁻¹，默认宽窗 EXAFS 依据不足。' if exafs=='unavailable'
        else f'可依据实测范围选择 k 窗，上限约 {cap:.1f} Å⁻¹。')
    if reason=='control_divergence':
        ex_text=(f'约从 {end:.0f} eV 起，样品与对照的差值持续低于起始能段水平，自动宽窗 EXAFS 已停用。'
                 '此界限用于选择工作窗；偏离原因与物理截点仍待核实。')
    elif reason=='control_inconclusive':
        ex_text='配对观测不足以核实相对衰减；当前只给出描述性近边处理。'
    elif reason=='control_overlap':
        ex_text=f'对照连续支持至约 {end:.0f} eV，可据共同能区选择 k 窗。'
    elif comparison and comparison['status']=='not_provided':
        ex_text+='未配对实测对照，单谱检查无法排除缓慢的几何形变。'
    return [{'dataset_id':dataset.id,'scope':scope,'status':status,'summary':msg,'evidence':dict(base),
             'action':action} for scope,status,msg,action in [
         ('near_edge',near,near_text,'查看近边结果' if ok else '核对能量、通道与原始测量'),
         ('exafs',exafs,ex_text,'查看可用近边谱' if exafs=='unavailable' else '查看实际拟合窗')]]


def fit_scope_problem(project,intent,finding):
    if finding['scope']!='exafs' or finding['dataset_id'] not in intent.dataset_ids:
        return None
    from .auto_models import resolve_model, transform_model
    if finding['evidence'].get('normalization_check',{}).get('status') in ('unresolved','local_only','descriptive_only'):
        return finding['summary']
    if finding['evidence'].get('reason') in WIDE_EXAFS_UNSUPPORTED | UNRESOLVED_EDGES:
        return finding['summary']
    if intent.model_id or intent.model_recipe_id:
        try:
            model,_=resolve_model(project,intent)
            model=transform_model(model,intent.fit.get('transform_overrides'))
        except (ValueError,RuntimeError):
            return None  # The model validator will report this error directly.
        binding=next((b for b in model.bindings if b.dataset_id==finding['dataset_id']),None)
        if binding:
            required=binding.transform.kmax+binding.transform.dk/2
            if required>finding['evidence']['k_limit']+.001:
                return f'拟合窗口含过渡段需要 {required:.1f} Å⁻¹，已超出实测可用范围。'+finding['summary']
            return None
    return finding['summary'] if finding['status']=='unavailable' else None


def evaluate_source(store, project, dataset, intent):
    from .auto_processing import _edge_prior, inspect_input
    if dataset.kind!='mu':
        return []
    x, y, rows = inspect_input(store,project.id,dataset,allow_missing=True,return_mask=True)
    overrides = {**intent.processing_overrides, **intent.dataset_overrides.get(dataset.id,{})}
    cal=next((c for c in project.calibrations if c.id==intent.calibration_ids.get(dataset.id)),None)
    shift=float(overrides.get('energy_shift',0)) + (cal.value if cal else 0)
    x=x+shift
    try:
        e0, following, edge_info = _edge_prior(dataset,x,y,overrides,intent.conditions)
    except ProjectError as exc:
        bound=intent.conditions.get('geometry_controls',{}).get(dataset.id)
        if not exc.code.startswith('edge_search_') and not (bound and exc.code=='declared_edge_coverage'):
            raise
        _,reason,comparison=measured_domain(store,project,dataset,intent.conditions,x,y,None,None,shift)
        return assessment(dataset,x,y,None,None,reason,(~rows).sum(),len(rows),comparison)
    declared=intent.conditions.get('next_edge_eV',dataset.metadata.get('next_edge_eV'))
    if isinstance(declared,dict):
        declared=declared.get(dataset.id)
    edges=[float(v) for v in (following,declared) if isinstance(v,(float,int)) and np.isfinite(v)]
    end,reason,comparison=measured_domain(store,project,dataset,intent.conditions,x,y,e0,
                                          min(edges)-30 if edges else None,shift,explicit_origin=overrides.get('e0') is not None,
                                          search_range=edge_info.get('search_range_eV'))
    if end is None and reason not in UNRESOLVED_EDGES:
        return []
    findings = assessment(dataset,x,y,e0,end,reason,(~rows).sum(),len(rows),comparison)
    if reason in UNRESOLVED_EDGES or not intent.guided_version or intent.use_existing_processing:
        return findings
    # Use exactly the proposal with the user's effective calibration, mapping,
    # masks and overrides. A distinct parameter/coverage issue retains its own route.
    from .auto_processing import resolve_settings
    try:
        _,_,_,ev,_,_ = resolve_settings(store,project,dataset,intent)
        check = ev.get('normalization_check')
    except (ValueError,RuntimeError) as exc:
        check = getattr(exc,'details',{}) if getattr(exc,'code',None) in (
            'normalization_unresolved','normalization_exafs_unsupported') else None
    if not check:
        return findings
    for finding in findings:
        ev = finding['evidence']
        ev.update(normalization_check=check, acquired_range_eV=[float(x[0]),float(x[-1])],
                  usable_max_eV=check['output_range_eV'][1] if check['output_range_eV'] else None,
                  k_limit=None)
        if check.get('early_domain'):
            ev['original_domain_reason']=ev['reason']
            ev['reason']='early_domain_review'
        if finding['scope']=='near_edge':
            finding.update(status='limited' if check['status'] in ('local_only','descriptive_only') else 'inconclusive',
                           summary=check['summary'], action='查看归一化依据与原始测点')
        else:
            finding.update(status='unavailable',summary='当前归一化方案未建立高 k 幅度依据，暂停自动 EXAFS 与结构拟合。',
                           action='核对归一化基线及独立的高能段测量')
    return findings
