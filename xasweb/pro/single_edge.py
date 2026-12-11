"""Evaluate a proposed absorption edge using only the native single-scan signal."""
import numpy as np
from scipy.ndimage import gaussian_filter1d

METHOD = 'single-edge-step-and-location-v1'
MAX_GAP_EV = 12.0


def _mad(values):
    return float(1.4826*np.median(abs(values-np.median(values))))


def _background(x, y, e0):
    """Robust local slope from equally spaced pre-edge bins and their medians."""
    use=(x>=e0-55.) & (x<=e0-7.)
    pre_x=x[use]; pre_y=y[use]
    if len(pre_x)<4 or np.ptp(pre_x)<7.:
        return None
    boundaries=np.linspace(pre_x[0], np.nextafter(pre_x[-1],np.inf), min(7,len(pre_x))+1)
    anchors=[]
    for left,right in zip(boundaries,boundaries[1:]):
        take=(pre_x>=left)&(pre_x<right)
        if take.any():
            anchors.append((np.median(pre_x[take]),np.median(pre_y[take])))
    if len(anchors)<3:
        return None
    slopes=[(by-ay)/(bx-ax) for i,(ax,ay) in enumerate(anchors) for bx,by in anchors[i+1:]]
    slope=float(np.median(slopes))
    intercept=float(np.median(pre_y-slope*(pre_x-e0)))
    residual=pre_y-intercept-slope*(pre_x-e0)
    scatter=max(_mad(residual),_mad(np.diff(residual))/np.sqrt(2.))
    return intercept,slope,float(scatter)


def _result(evidence, reasons, message):
    evidence.update(status='inconclusive' if reasons else 'supported',reasons=reasons,summary=message)
    return evidence


def check_single_edge(energy, mu, candidate_e0):
    """Check support for an existing origin; no shift, re-estimation or correction."""
    energy=np.asarray(energy,dtype=float);mu=np.asarray(mu,dtype=float)
    finite_candidate=candidate_e0 is not None and np.isfinite(candidate_e0)
    e0=float(candidate_e0) if finite_candidate else None
    near=np.ones(len(energy),dtype=bool) if e0 is None else (abs(energy-e0)<=65.)
    indices=np.flatnonzero(near)
    display=indices[np.unique(np.linspace(0,len(indices)-1,min(160,len(indices)),dtype=int))] if len(indices) else indices
    evidence={'method':METHOD,'candidate_e0_eV':e0,'acquired_range_eV':[float(energy[0]),float(energy[-1])],
              'window_eV':[float(energy[indices[0]]),float(energy[indices[-1]])] if len(indices) else None,
              'native_points_in_window':len(indices),'display_points':len(display),'display_subsampled':len(display)<len(indices),
              'raw_near_edge_points':np.column_stack((energy[display],mu[display])).tolist(),
              'display_note':'点为原始测量能标上的有限信号，最多等索引选取160点；导数诊断未改变处理或导出数组。',
              'native_spacing_eV':None,'scale_eV':[],'peak_eV':[],'peak_spread_eV':None,
              'signal_scatter':None,'step_threshold_signal':None,'step_estimates':[],
              'interpretation':'多尺度位置离散与原信号散布均是描述量，未标定绝对能量或统计置信区间。'}
    if e0 is None:
        return _result(evidence,['no_measured_candidate'],'原始谱未给出位于有效搜索范围内的候选边位。')
    # Select the measured contiguous segment containing the origin. In
    # particular, an internal hole cannot become a smooth apparent edge.
    holes=np.flatnonzero(np.diff(energy)>MAX_GAP_EV)
    if any(energy[i]<e0<energy[i+1] for i in holes):
        return _result(evidence,['edge_sampling_gap'],'候选边位位于原始测点空缺中，不能核实边位。')
    earlier=holes[energy[holes+1]<=e0]
    later=holes[energy[holes]>=e0]
    first=earlier[-1]+1 if len(earlier) else 0
    last=later[0]+1 if len(later) else len(energy)
    x=energy[first:last]; y=mu[first:last]; around=abs(x-e0)<=65.;x=x[around];y=y[around]
    if len(x)<8 or x[0]>e0-12. or x[-1]<e0+26.:
        return _result(evidence,['insufficient_context'],'候选边位前后连续的实测能区或点数不足，无法检验持续阶跃。')
    background=_background(x,y,e0)
    if background is None:
        return _result(evidence,['insufficient_preedge'],'候选位置前的原始测点不足以建立局部背景，无法核实边位。')
    offset,slope,scatter=background
    floor=256*np.finfo(float).eps*max(float(np.max(abs(y))),np.finfo(float).tiny)
    threshold=max(3.*scatter,floor)
    evidence.update(preedge_level_at_origin=offset,preedge_slope_per_eV=slope,
                    signal_scatter=scatter,step_threshold_signal=threshold)
    for lo,hi in [(6.,17.),(17.,32.),(32.,50.)]:
        positions=(x>=e0+lo)&(x<e0+hi)
        bx=x[positions]
        supported=len(bx)>=2 and np.ptp(bx)>=(hi-lo)*.25
        jump=float(np.median(y[positions]-offset-slope*(bx-e0))) if supported else None
        evidence['step_estimates'].append(dict(window_eV=[e0+lo,e0+hi],native_points=int(len(bx)),
                 step_signal=jump,positive=bool(jump is not None and jump>threshold)))
    steps=evidence['step_estimates'];positive=sum(s['positive'] for s in steps)
    evidence['positive_step_windows']=positive
    # Native near-edge spacing governs resolution. The diagnostic regular
    # grid does not add independent observations or replace the working E0.
    core=x[abs(x-e0)<=24.]
    if len(core)<4:
        return _result(evidence,['insufficient_near_edge_points'],'候选位置附近原始测点不足，不能解析导数位置。')
    spacing=float(np.median(np.diff(core)))
    sigma=max(2.,spacing); step=max(.2,min(1.,spacing))
    g=np.arange(x[0],x[-1]+step*.001,step)
    signal=np.interp(g,x,y)
    ratios=[]; tol=max(10.,2.*spacing); derivative_floor=floor/max(1.,sigma)
    for width in [sigma,2.*sigma,4.*sigma]:
        valid=(abs(g-e0)<=45.)&(g>=g[0]+width)&(g<=g[-1]-width)
        local=valid & (abs(g-e0)<=tol)
        if not local.any():
            continue
        derivative=gaussian_filter1d(signal,width/step,order=1,mode='nearest')/step
        highest=float(np.max(derivative[valid]))
        local_slope=float(np.max(derivative[local]))
        positive_floor=max(0.,slope)+derivative_floor
        ratio=(local_slope-slope)/(highest-slope) if highest>positive_floor and local_slope>positive_floor else 0.
        ratios.append(float(ratio));evidence['scale_eV'].append(float(width))
        evidence['peak_eV'].append(float(g[valid][np.argmax(derivative[valid])]))
    peaks=np.asarray(evidence['peak_eV'])
    evidence.update(native_spacing_eV=spacing,peak_spread_eV=float(np.ptp(peaks)) if len(peaks) else None,
                    local_slope_fraction=ratios,location_tolerance_eV=tol)
    reasons=[]
    if sum(s['step_signal'] is not None for s in steps)<2:
        reasons.append('insufficient_postedge_windows')
    elif positive<2:
        reasons.append('no_sustained_step')
    if len(peaks)<2:
        reasons.append('insufficient_derivative_support')
    else:
        local_consensus=np.count_nonzero(np.asarray(ratios)>=.35)>=2
        coincident=np.any((abs(peaks-e0)<=tol)&(np.asarray(ratios)>0.))
        spread=np.ptp(peaks)>max(15.,4.*spacing)
        if (not coincident or spread) and not local_consensus:
            reasons.append('unstable_edge_location')
    if reasons:
        messages={'no_sustained_step':'边后多个实测区间未给出可分辨的持续正阶跃',
                  'insufficient_postedge_windows':'候选位置后的实测区间不足以检验持续阶跃',
                  'insufficient_derivative_support':'原始测点不足以比较多个导数尺度',
                  'unstable_edge_location':'不同尺度未在候选附近给出一致上升沿'}
        return _result(evidence,reasons,'；'.join(messages[r] for r in reasons)+'。请核对原始通道、采样和测量记录。')
    return _result(evidence,[],'候选边位附近有可分辨的上升沿和持续吸收阶跃，原处理边位保留。')
