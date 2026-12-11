"""Native signal-scale checks. Equal-energy bins are diagnostic only."""
import numpy as np
from larch.math import index_of, index_nearest
from larch.xafs.pre_edge import polyfit
from .normalization_check import FIT_KEYS, _fit
from .single_edge import check_single_edge

METHOD = 'native-amplitude-support-v2'


def _mad(v):
    return float(1.4826*np.median(abs(v-np.median(v))))


def _noise(x, y, e0):
    bands = []
    for lo,hi in ((-50,-7),(8,35),(35,65)):
        use=(x>=e0+lo)&(x<e0+hi)
        a,b=x[use],y[use]
        d=np.diff(a)
        good=(d[:-1]<=6)&(d[1:]<=6)
        if np.count_nonzero(good)>=6:
            w=d[:-1]/(d[:-1]+d[1:])
            innovations=(b[1:-1]-(1-w)*b[:-2]-w*b[2:])/np.sqrt(1+(1-w)**2+w*w)
            scatter=_mad(innovations[good])
        else:
            scatter=None
        bands.append(dict(offsets_eV=[lo,hi],native_points=len(a),native_triplets=int(good.sum()),scatter=scatter))
    return bands


def _line(x,y,e0,lo,hi):
    t=x-e0; keep=(t>=lo)&(t<hi);t=t[keep];v=y[keep]
    if len(t)<6 or np.ptp(t)<.80*(hi-lo) or (lo>0 and np.max(np.diff(t))>12.):
        return None
    bins=np.floor((t-lo)/5.).astype(int)
    bx=[];by=[]
    for b in np.unique(bins):
        inside=bins==b
        bx.append(np.median(t[inside]));by.append(np.median(v[inside]))
    if len(bx)<6:
        return None
    slope,intercept=np.polyfit(bx,by,1)
    return dict(offsets_eV=[lo,hi],bins=len(bx),native_points=len(t),intercept_at_e0=float(intercept),
                slope_per_eV=float(slope),residual_mad=_mad(by-(slope*np.asarray(bx)+intercept)))


def _pre(x,y,e0,c):
    lo=index_of(x,e0+c['pre1']);hi=index_nearest(x,e0+c['pre2'])
    if hi-lo<5:
        return None
    coeff=polyfit(x[lo:hi],y[lo:hi],1)
    return dict(pre1=c['pre1'],pre2=c['pre2'],e0=e0,offset=float(coeff[0]),slope=float(coeff[1]),
                pre_points=int(hi-lo),pre_range_eV=[float(x[lo]),float(x[hi-1])])


def _step(shape):
    good=[v['step_signal'] for v in shape['step_estimates'] if v['positive']]
    return float(np.median(good)) if good else None


def early_support(x,y,e0,end,shape):
    """An early raw-domain alarm can preserve source-unit data without broadening the cap."""
    if not shape or shape['status']!='supported' or not (22 <= end-e0 <= 40.000001):
        return None
    jump=_step(shape); slope=shape.get('preedge_slope_per_eV')
    start=shape.get('preedge_level_at_origin')
    info=dict(original_cap_eV=float(end),original_reason='unstable_postedge',continuum_supported=False,
              detrended_bin_steps=[],local_pre_slope_per_eV=slope,local_step=jump)
    if not jump or slope is None or start is None or -slope*40 < .5*jump:
        return info
    stop=int(np.searchsorted(x,e0+300.))
    region=x[np.searchsorted(x,e0-7):min(stop+1,len(x))]
    if len(region)<6 or x[-1]<e0+300 or np.max(np.diff(region))>12:
        return info
    for lo in (28.,40.,52.):
        use=(x>=e0+lo)&(x<e0+lo+12.)
        if use.sum()<4:
            return info
        info['detrended_bin_steps'].append(float(np.median(y[use]-start-slope*(x[use]-e0))))
    fractions=[b['scatter']/jump for b in _noise(x,y,e0) if b['scatter'] is not None]
    info['continuum_supported']=bool(min(info['detrended_bin_steps'])>.4*jump and sum(v<.12 for v in fractions)>=2)
    return info


def _bounds(x,e0,pre1,upper):
    first=max(0,np.searchsorted(x,e0+pre1,side='right')-1)
    last=min(len(x)-1,np.searchsorted(x,upper,side='left'))
    return [float(x[first]),float(x[last])]


def native_scale(x,y,e0,automatic,chosen,overrides,shape,raw_hash,early=None,accepted_fit=None):
    shape=shape or check_single_edge(x,y,e0)
    if shape['status']!='supported' or _step(shape) is None:
        return None
    jump=_step(shape)
    manual=sorted(set(overrides).intersection(FIT_KEYS))
    current=_fit(x,y,e0,chosen)
    gain=current['signed_step']; budgets=[jump]
    scale_gain=(accepted_fit or current)['signed_step']
    if scale_gain is not None and scale_gain>0:
        budgets.append(scale_gain)
    scale=min(budgets);noise=_noise(x,y,e0)
    for band in noise:
        band['fraction_of_step']=None if band['scatter'] is None else band['scatter']/scale
    f=sorted([b['fraction_of_step'] for b in noise if b['scatter'] is not None],reverse=True)
    strong=bool(f and (f[0]>=.25 or (len(f)>=2 and f[1]>=.15)))
    moderate=len(f)>=2 and f[0]>=.075 and f[1]>=.04
    pre_note=moderate and not any((b['fraction_of_step'] or 0.)>=.075 for b in noise[1:])
    moderate=moderate and not pre_note
    incomplete=shape['positive_step_windows']<3
    if not(strong or moderate or incomplete or early):
        if pre_note:
            return dict(status='preedge_precision_note',native_noise_bands=noise,
                        summary=f'边前测点散布约为阶跃的 {noise[0]["fraction_of_step"]:.0%}，边后的单点散布较小。定量使用前请核对边前基线。')
        return None
    reasons=[]
    if strong or moderate:reasons.append('native_scatter_high' if strong else 'native_scatter_moderate')
    if incomplete:reasons.append('incomplete_local_step_support')
    if early:reasons.append('short_background_domain')
    line=_pre(x,y,e0,chosen)
    if line is None:
        return None
    cap=min(x[-1],e0+65.,early['original_cap_eV'] if early else np.inf)
    # Source-unit output needs no point beyond a pre-existing domain cap.
    cap=float(x[max(0,np.searchsorted(x,cap,side='right')-1)])
    ev=dict(method=METHOD,status='descriptive_only',source_sha256=raw_hash,e0_eV=float(e0),
            default_fit=_fit(x,y,e0,automatic) if manual else current,selected_fit=None,
            local_trials=[],wide_trials=[],manual_fields=manual,reasons=reasons,
            requested_fit=current,signal_scatter=shape['signal_scatter'],local_step_estimates=shape['step_estimates'],
            native_noise_bands=noise,noise_scale_signal=scale,noise_budget_fractions={'high':[.15,.25],'moderate':[.04,.075]},
            equal_bin_width_eV=5.,continuum_trials=[],early_domain=early,pre_edge_line=line,
            output_range_eV=_bounds(x,e0,chosen['pre1'],cap),native_signal_units=True,
            summary='边位仍可描述，单谱无法稳定确定归一化幅度。保留原始吸收和扣除边前基线后的信号。')
    if strong:
        ev['summary']='边位可辨，原生测点散布相对阶跃过大。只交付原始吸收和边前扣除结果，两者均保留原信号单位。'
        return ev
    if early and not early['continuum_supported']:
        ev['reasons'].append('limited_contiguous_scale_support')
        return ev
    pre=_line(x,y,e0,-130.,-25.)
    if pre is None:
        ev['reasons'].append('insufficient_continuum_pre_bins');return ev
    ev['equal_bin_pre']=pre
    for lo,hi in ((60.,230.),(75.,270.),(90.,300.)):
        post=_line(x,y,e0,lo,hi)
        if post is None:
            ev['reasons'].append('insufficient_continuum_post_bins');return ev
        post['signed_step']=post['intercept_at_e0']-pre['intercept_at_e0']
        ev['continuum_trials'].append(post)
    trials=ev['continuum_trials'];steps=[t['signed_step'] for t in trials]
    if any(t['signed_step']<=5*max(1e-12,t['residual_mad'],pre['residual_mad']) for t in trials) or max(steps)>1.25*min(steps):
        ev['reasons'].append('unstable_equal_bin_intercepts');return ev
    center=float(np.median(steps));ev['continuum_center']=center
    test=_fit(x,y,e0,dict(chosen,norm1=75.,norm2=270.,nnorm=1))
    ev['local_trials']=[test]
    if test['signed_step'] is None or abs(test['signed_step']/center-1)>.12:
        ev['reasons'].append('native_fit_disagrees_with_binned_scale');return ev
    if manual or (not early and gain is not None and abs(gain/center-1)<=.05):
        if gain is None or abs(gain/center-1)>.12:
            ev['reasons'].append('manual_fit_requires_review');return ev
        test=current
    ev.update(status='local_only',selected_fit=test,native_signal_units=False,
              output_range_eV=_bounds(x,e0,test['pre1'],e0+test['norm2']),
              summary='等能宽分箱的三组背景及原生测点拟合均支持正阶跃；只交付指定测量区间的描述性归一化，高能段幅度尚待独立测量核实。')
    return ev
