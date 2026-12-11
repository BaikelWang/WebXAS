"""Signed Larch normalization diagnostics on one measured absorption channel."""
import numpy as np
from larch.math import index_nearest, index_of
from larch.xafs.pre_edge import preedge

FIT_KEYS = ('pre1', 'pre2', 'norm1', 'norm2', 'nnorm')
METHOD = 'signed-normalization-local-v1'


def _fit(x, y, e0, settings):
    """Use the pinned Larch fit itself and report the occupied half-open slices."""
    pre1, pre2, norm1, norm2, order = (settings[k] for k in FIT_KEYS)
    entry = dict(pre1=pre1, pre2=pre2, norm1=norm1, norm2=norm2, nnorm=order,
                 signed_step=None, pre_points=0, post_points=0)
    if x[0] > e0 + pre1 or x[-1] < e0 + norm2 or pre2 <= pre1 or norm2 <= norm1:
        return entry
    pre = slice(index_of(x, e0 + pre1), index_nearest(x, e0 + pre2))
    post = slice(index_of(x, e0 + norm1), index_nearest(x, e0 + norm2))
    a, b = x[pre], x[post]
    entry.update(pre_points=len(a), post_points=len(b))
    if len(a) < 5 or len(b) < max(5, order+2):
        return entry
    v = preedge(x, y, e0=e0, nvict=0, npre=1, **{key: settings[key] for key in FIT_KEYS})
    i = index_nearest(x, e0)
    entry.update(pre_range_eV=[float(a[0]), float(a[-1])], post_range_eV=[float(b[0]), float(b[-1])],
                 pre_coefs=[float(c) for c in v['precoefs']], post_minus_pre_coefs=[float(c) for c in v['norm_coefs']],
                 pre_rms=float(np.sqrt(np.mean((y[pre]-v['pre_edge'][pre])**2))),
                 post_rms=float(np.sqrt(np.mean((y[post]-v['post_edge'][post])**2))),
                 max_post_gap_eV=float(np.diff(b).max()),
                 signed_step=float(v['post_edge'][i]-v['pre_edge'][i]),
                 evaluated_at_eV=float(x[i]))
    return entry


def _wide_risk(x, y, e0, fit, native, scatter, floor):
    value = fit['signed_step']
    if value is None or value <= floor:
        return 'nonpositive_or_unresolved_signed_step', []
    lo, hi = fit['norm1'], fit['norm2']
    if not native or hi-lo < 150 or fit['nnorm'] < 1:
        return None, []
    if value <= 3*scatter:
        return 'step_below_local_scatter', []
    if .5*native <= value <= 2*native:
        return None, []
    quarter = (hi-lo)/4
    trials = [_fit(x, y, e0, dict(fit, norm1=a, norm2=b)) for a,b in ((lo,hi-quarter),(lo+quarter,hi))]
    values = [value] + [t['signed_step'] for t in trials if t['signed_step'] is not None]
    if len(values)==3 and (min(values) <= floor or max(values) > 3*min(values)):
        return 'wide_window_sensitive_step', trials
    return None, trials


def _local_reasons(trials, native, scatter, floor):
    if any(t['signed_step'] is None or t['post_points'] < 8 for t in trials):
        return ['insufficient_local_coverage']
    if any(t['post_range_eV'][1]-t['post_range_eV'][0] < .7*(t['norm2']-t['norm1'])
           or t['max_post_gap_eV'] > 12 for t in trials):
        return ['sparse_local_window']
    values = [t['signed_step'] for t in trials]
    reasons = []
    if any(t['signed_step'] <= 3*max(t['pre_rms'], t['post_rms'], scatter, floor) for t in trials):
        reasons.append('local_step_not_resolved')
    if min(values) < .5*native or max(values) > 2*native:
        reasons.append('local_step_disagrees_with_native_signal')
    if min(values) <= 0 or max(values) > 2*min(values):
        reasons.append('local_window_sensitive_step')
    return reasons


def check_normalization(x, y, e0, automatic, chosen, overrides, shape, source_sha256):
    """Return detailed evidence only when the usual normalization needs attention."""
    x, y = np.asarray(x), np.asarray(y)
    manual = sorted(set(overrides).intersection(FIT_KEYS))
    if shape is None:
        from .single_edge import check_single_edge
        shape = check_single_edge(x, y, e0)
    jumps = [v['step_signal'] for v in shape['step_estimates'] if v.get('positive')]
    native = float(np.median(jumps)) if shape['status']=='supported' and len(jumps)==3 else None
    scatter = shape['signal_scatter'] or 0.
    floor = max(1.e-12, float(np.ptp(y))*1.e-8)
    default = _fit(x,y,e0,automatic)
    alert, wide = _wide_risk(x,y,e0,default,native,scatter,floor)
    selected = default
    selected_alert = alert
    selected_wide = []
    if manual:
        selected = _fit(x,y,e0,chosen)
        selected_alert, selected_wide = _wide_risk(x,y,e0,selected,native,scatter,floor)
    if not alert and not selected_alert:
        return None
    entry = dict(method=METHOD, status='unresolved', source_sha256=source_sha256, e0_eV=float(e0),
                 default_fit=default, selected_fit=selected if manual else None, wide_trials=wide,
                 manual_wide_trials=selected_wide, local_trials=[], manual_fields=manual,
                 local_step_estimates=list(shape['step_estimates']), signal_scatter=shape['signal_scatter'],
                 numerical_floor=floor, output_range_eV=None, reasons=[v for v in dict.fromkeys((alert,selected_alert)) if v],
                 summary='边位可辨，当前基线未得到稳定的正吸收阶跃。请核对透射或荧光列、前后边窗口及基线阶数。')
    if not native:
        entry['reasons'].append('insufficient_persistent_local_step')
        return entry
    if manual:
        lo, hi, order = (chosen[k] for k in ('norm1','norm2','nnorm'))
        if selected_alert or not (10 <= lo < hi <= 100 and hi-lo >= 25 and order <= 1):
            entry['reasons'].append('manual_fit_requires_review')
            entry['summary']='边位可辨，手动归一化方案未通过带符号阶跃或窗口稳定性检查。已保留设置，请核对能区及阶数。'
            return entry
        bands = [(lo,hi),(lo,hi-.3*(hi-lo)),(lo+.3*(hi-lo),hi)]
    else:
        order = 1
        bands = [(25.,75.),(25.,60.),(40.,75.)]
    trials = [_fit(x,y,e0,dict(chosen,norm1=a,norm2=b,nnorm=order)) for a,b in bands]
    entry['local_trials'] = trials
    problems = _local_reasons(trials,native,scatter,floor)
    if problems:
        entry['reasons'].extend(problems)
        return entry
    pick = trials[0]
    left = max(0, np.searchsorted(x,e0+pick['pre1'],side='right')-1)
    right = min(len(x)-1, np.searchsorted(x,e0+pick['norm2'],side='left'))
    entry.update(status='local_only', selected_fit=pick, output_range_eV=[float(x[left]),float(x[right])],
                 summary='宽窗背景对阶跃的外推不稳定。局部后边窗及两个端点扰动均支持正阶跃，只在记录的近边能区交付描述性归一化。')
    return entry
