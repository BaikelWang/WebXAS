"""Compare explicitly declared detector-element repeats without energy alignment."""
import re

import numpy as np

from .single_edge import check_single_edge

METHOD = 'detector-repeat-v1'
ARRAY_ROLES = {'same_side_excluding_target','same_side_including_target','opposite_side'}
MODELS = ((-110.,-25.,55.,175.), (-85.,-20.,70.,200.))
MESSAGES = {
    'insufficient_evidence':'现有测量、身份、单位或窗口不足以确认原尺度复现性。',
    'edge_conflict':'两次测量的实测候选边位差超过 6 eV，请核对能标与采集条件。',
    'repeat_consistent':'在指定能区和声明的可比单位下，两次独立采集的原尺度阶跃与近边形状一致。',
    'repeat_amplitude_mismatch':'边位可比，两种原尺度阶跃比与两段信号增益均显示复扫幅度不一致。请复核通道、增益和实验条件。',
    'repeat_shape_mismatch':'边位可比，保留区内同一元件的两次谱形差异超过本检查限值；偏离原因待核实。',
    'repeat_consistent_array_differs':'同一元件两次复扫相符，两次相对指定阵列均出现方向一致的连续谱形偏离。该结果依赖所选阵列和能区。',
}


def _inputs(curve):
    name=curve.get('dataset_id'); digest=curve.get('source_sha256')
    if not name or not isinstance(digest,str) or re.fullmatch('[0-9a-fA-F]{64}',digest) is None:
        raise ValueError('missing_source_identity')
    x=np.asarray(curve['energy_eV'],float); y=np.asarray(curve['signal'],float)
    if x.ndim!=1 or y.shape!=x.shape or len(x)<12 or not np.isfinite(x).all() or not np.isfinite(y).all() or np.any(np.diff(x)<=0):
        raise ValueError('invalid_native_grid')
    if curve.get('e0_eV') is None:
        raise ValueError('missing_measured_origin')
    e0=float(curve['e0_eV'])
    if not np.isfinite(e0) or not x[0]<e0<x[-1]:
        raise ValueError('invalid_measured_origin')
    shape=check_single_edge(x,y,e0)
    meta={k:curve.get(k) for k in ('dataset_id','source_sha256','detector_id','acquisition_id','signal_unit')}
    meta.update(e0_eV=e0,native_points=len(x),range_eV=[float(x[0]),float(x[-1])],
                native_edge_status=shape['status'],native_edge_reasons=shape['reasons'],native_peak_eV=shape['peak_eV'])
    return x,y,meta


def _line(t,y,lo,hi):
    use=(t>=lo)&(t<hi);u=t[use];v=y[use]
    if len(u)<6 or u[-1]-u[0]<.75*(hi-lo) or (lo>0 and np.max(np.diff(u))>15):
        raise ValueError('insufficient_fit_window')
    bins=np.floor((u-lo)/5.).astype(int)
    keys=np.unique(bins)
    if len(keys)<6:
        raise ValueError('insufficient_occupied_bins')
    xx=np.array([np.median(u[bins==k]) for k in keys]);yy=np.array([np.median(v[bins==k]) for k in keys])
    slope,level=np.polyfit(xx,yy,1)
    residual=yy-level-slope*xx
    return dict(offsets_eV=[lo,hi],sampled_offsets_eV=[float(u[0]),float(u[-1])],
                native_points=len(u),occupied_bins=len(keys),slope=float(slope),intercept=float(level),
                residual_mad=float(1.4826*np.median(abs(residual-np.median(residual)))))


def _model(obs,anchor):
    x,y,m=obs;t=x-anchor;fits=[]
    for p,q,a,b in MODELS:
        pre=_line(t,y,p,q);post=_line(t,y,a,b);step=post['intercept']-pre['intercept']
        fits.append(dict(pre=pre,post=post,signed_step=float(step)))
    m['fits']=fits;m['signed_steps']=[v['signed_step'] for v in fits]
    for f in fits:
        if f['signed_step']<=max(1.e-12,4*f['pre']['residual_mad'],4*f['post']['residual_mad']):
            raise ValueError('signed_step_not_resolved')
    m['median_signed_step']=float(np.median(m['signed_steps']))
    pre=fits[0]['pre']
    return x,y-(pre['intercept']+pre['slope']*t),m


def _grid(a,b,anchor):
    count=lambda x:np.count_nonzero((x>=anchor-8)&(x<anchor+84))
    choose_a=count(a[0])<=count(b[0]);grid_src,other=(a,b) if choose_a else (b,a)
    x,y=grid_src[:2];u,v=other[:2];take=(x>=anchor-8)&(x<anchor+84)
    x=x[take];y=y[take]
    k=np.searchsorted(u,x)
    left=np.clip(k-1,0,len(u)-1);right=np.clip(k,0,len(u)-1)
    supported=(x>=u[0])&(x<=u[-1])&((u[right]==x)|(u[right]-u[left]<=4.))
    x=x[supported];y=y[supported];other_y=np.interp(x,u,v)
    return (x,y,other_y) if choose_a else (x,other_y,y)


def _region(x,y,z,anchor,lo,hi):
    use=(x>=anchor+lo)&(x<anchor+hi)
    xx,yy,zz=x[use],y[use],z[use]
    keys=np.floor((xx-anchor)/2.).astype(int);groups=np.unique(keys)
    if len(groups)<8 or xx[-1]-xx[0]<.75*(hi-lo):
        raise ValueError('insufficient_common_samples')
    med=np.array([[float(np.median(xx[keys==k])),float(np.median(yy[keys==k])),float(np.median(zz[keys==k]))] for k in groups])
    return keys,groups,med,yy,zz


def _paired(a,b,anchor,units):
    x,y,z=_grid(a,b,anchor)
    ratios=[v/u for u,v in zip(a[2]['signed_steps'],b[2]['signed_steps'])]
    gains=[];training=[]
    for lo,hi in ((24,54),(54,84)):
        _,keys,med,_,_=_region(x,y,z,anchor,lo,hi);left,right=med[:,1:].T
        cross=np.dot(left,right)
        if np.dot(left,left)<=0 or np.dot(right,right)<=0 or cross<=0:
            raise ValueError('nonpositive_flank_gain')
        gain=float(np.sqrt(np.dot(right,right)/np.dot(left,left)))
        gains.append(gain);training.append(dict(offsets_eV=[lo,hi],occupied_bins=len(keys),gain=gain))
    gain=float(np.sqrt(gains[0]*gains[1]))
    keys,groups,med,yy,zz=_region(x,y,z,anchor,-8,22)
    scale=a[2]['median_signed_step']
    native=(zz/gain-yy)/scale
    resid=(med[:,2]/gain-med[:,1])/scale
    native_rms=float(np.sqrt(np.mean([np.mean(native[keys==k]**2) for k in groups])))
    raw_rms=float(np.sqrt(np.mean([np.mean((zz[keys==k]-yy[keys==k])**2) for k in groups]))) if units else None
    bin_rms=float(np.sqrt(np.mean(resid**2)))
    signs=np.where(abs(resid)>.12,np.sign(resid),0);coherent=any(np.all(np.diff(groups[i:i+3])==1) and signs[i]!=0 and np.all(signs[i:i+3]==signs[i]) for i in range(len(groups)-2))
    shape_problem=bool((bin_rms>.12 and coherent) or native_rms>.18)
    peak=med[:,1]>=np.quantile(med[:,1],.75)
    all_ratios=ratios+gains
    amp=('lower' if max(all_ratios)<.8 else 'higher' if min(all_ratios)>1.25 else
         'consistent' if min(all_ratios)>=.8 and max(all_ratios)<=1.25 else 'mixed')
    rows=[[float(e),float(u),float(v),float(r)] for (e,u,v),r in zip(med,resid)]
    return dict(first_dataset_id=a[2]['dataset_id'],second_dataset_id=b[2]['dataset_id'],
                relative_direction='second / first',shared_anchor_eV=anchor,common_range_eV=[float(x[0]),float(x[-1])],
                holdout_range_eV=[anchor-8,anchor+22],raw_step_ratios=ratios,training=training,flank_gains=gains,
                raw_gain_ratio=gain,calculated_on_original_signal=True,signal_units_comparable=units,
                amplitude_state=amp if units else 'units_not_comparable',same_unit_raw_rms=raw_rms,
                shape_native_rms=native_rms,shape_binned_rms=bin_rms,shape_top_bias=float(np.mean(resid[peak])),
                coherent_three_bins=bool(coherent),shape_mismatch=shape_problem,holdout_native_points=len(yy),
                holdout_bins=[int(v) for v in groups],profile_columns=['energy_eV','first_pre_subtracted','second_pre_subtracted','gain_adjusted_residual_in_first_step'],
                profile_rows=rows)


def compare_detector_repeats(target,repeat,*,comparable_units=False,array_control=None,array_relationship=None):
    """Assess explicitly linked observations. No processing settings or source arrays are changed."""
    out=dict(method=METHOD,status='insufficient_evidence',summary=MESSAGES['insufficient_evidence'],reasons=[],
             target=None,repeat=None,array_control=None,repeat_comparison=None,array_comparison=None,
             edge_difference_eV=None,edge_tolerance_eV=6.,shared_anchor_eV=None,
             scope='单元件、同一样品状态的两次采集；原能标无平移，未作校正或合并。本质检不能单独确定偏离的物理成因。')
    def finish(state,reason=None):
        out['status']=state;out['summary']=MESSAGES[state]
        if reason:out['reasons'].append(reason)
        return out
    try:
        a=_inputs(target);out['target']=a[2]
        b=_inputs(repeat);out['repeat']=b[2]
        if a[2]['dataset_id']==b[2]['dataset_id'] or a[2]['source_sha256'].lower()==b[2]['source_sha256'].lower() or (
            np.array_equal(a[0],b[0]) and np.array_equal(a[1],b[1])):
            return finish('insufficient_evidence','duplicate_observation')
        if a[2]['acquisition_id'] and a[2]['acquisition_id']==b[2]['acquisition_id']:
            return finish('insufficient_evidence','independent_acquisition_not_established')
        if all(v[2]['detector_id'] for v in (a,b)) and a[2]['detector_id']!=b[2]['detector_id']:
            return finish('insufficient_evidence','detector_identity_conflict')
        if comparable_units is True and all(v[2]['signal_unit'] for v in (a,b)) and a[2]['signal_unit']!=b[2]['signal_unit']:
            return finish('insufficient_evidence','signal_unit_conflict')
        origin=float((a[2]['e0_eV']+b[2]['e0_eV'])/2);out['shared_anchor_eV']=origin
        delta=float(b[2]['e0_eV']-a[2]['e0_eV']);out['edge_difference_eV']=delta
        if any(v[2]['native_edge_status']!='supported' for v in (a,b)):
            return finish('insufficient_evidence','native_edge_not_supported')
        if abs(delta)>6.:
            return finish('edge_conflict','native_origin_disagreement')
        a=_model(a,origin);b=_model(b,origin)
        pair=_paired(a,b,origin,comparable_units is True);out['repeat_comparison']=pair
    except (ValueError,KeyError,TypeError,IndexError,np.linalg.LinAlgError) as exc:
        return finish('insufficient_evidence',str(exc))
    arr_diff=False
    if array_control is not None:
        ac=dict(relationship=array_relationship,status='inconclusive',target_to_array=None,repeat_to_array=None,residual_cosine=None)
        out['array_comparison']=ac
        try:
            if array_relationship not in ARRAY_ROLES:raise ValueError('invalid_array_relationship')
            c=_inputs(array_control);out['array_control']=c[2]
            if c[2]['dataset_id'] in (a[2]['dataset_id'],b[2]['dataset_id']):raise ValueError('array_identity_conflict')
            if c[2]['acquisition_id'] and a[2]['acquisition_id'] and c[2]['acquisition_id']!=a[2]['acquisition_id']:
                raise ValueError('array_acquisition_not_contemporaneous')
            if c[2]['native_edge_status']!='supported' or abs(c[2]['e0_eV']-origin)>6.:
                raise ValueError('array_origin_inconclusive')
            c=_model(c,origin);u=_paired(a,c,origin,False);v=_paired(b,c,origin,False)
            ac.update(target_to_array=u,repeat_to_array=v)
            offsets=np.intersect1d(u['holdout_bins'],v['holdout_bins'])
            if len(offsets)<8:raise ValueError('array_common_holdout_insufficient')
            residual=lambda p:np.array([p['profile_rows'][p['holdout_bins'].index(k)][3] for k in offsets])
            r,s=residual(u),residual(v);den=np.linalg.norm(r)*np.linalg.norm(s)
            cosine=float(np.clip(np.dot(r,s)/den,-1.,1.)) if den>0 else None
            arr_diff=bool(all(p['shape_binned_rms']>.12 and p['coherent_three_bins'] for p in (u,v)) and cosine is not None and cosine>=.60)
            ac.update(residual_cosine=cosine,status='coherent_difference' if arr_diff else
                      'shape_consistent' if not(u['shape_mismatch'] or v['shape_mismatch']) else 'inconclusive')
        except (ValueError,KeyError,TypeError,IndexError,np.linalg.LinAlgError) as exc:
            ac['reason']=str(exc)
    if pair['amplitude_state'] in ('higher','lower'):
        return finish('repeat_amplitude_mismatch','original_scale_disagreement')
    if pair['shape_mismatch']:
        return finish('repeat_shape_mismatch','heldout_shape_disagreement')
    if pair['amplitude_state']!='consistent':
        return finish('insufficient_evidence',pair['amplitude_state'])
    return finish('repeat_consistent_array_differs' if arr_diff else 'repeat_consistent')
