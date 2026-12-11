import hashlib

import numpy as np
import pytest
from scipy.special import expit
from xasweb.pro.detector_repeat import compare_detector_repeats


def curve(n,*,scale=1.,edge=9000.,feature=0.,offset=.0,noise=.003):
    x=9000.+np.arange(-150.,225.,.5); t=x-edge
    y=.20+offset+.0002*t+scale*(expit(t/1.4)+.3*np.exp(-((t-7)/3.)**2)
                                  +feature*np.exp(-((t-10)/7.)**2))
    y+=scale*noise*np.random.default_rng(n).normal(size=len(t))
    return dict(dataset_id='s'+str(n),source_sha256=hashlib.sha256(y.tobytes()).hexdigest(),
                acquisition_id='scan'+str(n),detector_id='pixel01',signal_unit='fluorescence/I0',
                e0_eV=edge,energy_eV=x,signal=y)


def test_raw_gain_cannot_disappear_after_shape_adjustment():
    a,b=curve(1),curve(2,scale=1.7,offset=.08)
    q=compare_detector_repeats(a,b,comparable_units=True)
    assert q['status']=='repeat_amplitude_mismatch'
    c=q['repeat_comparison']
    assert 1.68<c['raw_gain_ratio']<1.72 and c['same_unit_raw_rms']>.5
    assert c['shape_binned_rms']<.008 and c['shape_native_rms']<.01
    assert min(c['raw_step_ratios'])>1.65
    assert abs(q['target']['fits'][0]['pre']['intercept']-.2)<.002
    reversed_=compare_detector_repeats(b,a,comparable_units=True)['repeat_comparison']
    assert reversed_['amplitude_state']=='lower'
    assert np.isclose(reversed_['raw_gain_ratio']*c['raw_gain_ratio'],1.,atol=1e-10)


def test_repeat_and_shared_array_shape_are_separate():
    a,b,d=curve(1),curve(2),curve(3,scale=32.,feature=.55)
    d.update(detector_id='array',acquisition_id=a['acquisition_id'])
    q=compare_detector_repeats(a,b,comparable_units=True,array_control=d,array_relationship='same_side_excluding_target')
    assert q['status']=='repeat_consistent_array_differs'
    c=q['array_comparison']
    assert c['residual_cosine']>.99 and c['target_to_array']['shape_binned_rms']>.15
    assert c['target_to_array']['amplitude_state']=='units_not_comparable'
    assert compare_detector_repeats(a,b,comparable_units=True)['status']=='repeat_consistent'


def test_residual_shape_is_held_out_from_gain_fitting():
    q=compare_detector_repeats(curve(1),curve(2,feature=.55),comparable_units=True)
    assert q['status']=='repeat_shape_mismatch'
    c=q['repeat_comparison'];assert c['coherent_three_bins']
    assert abs(c['raw_gain_ratio']-1)<.012
    assert q['repeat']['e0_eV']==q['target']['e0_eV']


@pytest.mark.parametrize('kind,expected',[
 ('units','units_not_comparable'),('identity','detector_identity_conflict'),('same','duplicate_observation'),
 ('acquisition','independent_acquisition_not_established'),('unit_conflict','signal_unit_conflict'),
 ('gap','insufficient_fit_window'),('flat','native_edge_not_supported')])
def test_unsupported_comparisons_keep_observed_constraints(kind,expected):
    a,b=curve(1),curve(2)
    if kind=='identity':b['detector_id']='different'
    elif kind=='same':b['signal']=a['signal']
    elif kind=='acquisition':b['acquisition_id']=a['acquisition_id']
    elif kind=='unit_conflict':b['signal_unit']='counts'
    elif kind=='flat':b['signal']=np.zeros_like(b['signal'])
    elif kind=='gap':
        keep=(b['energy_eV']<9090)|(b['energy_eV']>9130)
        b['energy_eV']=b['energy_eV'][keep];b['signal']=b['signal'][keep]
    q=compare_detector_repeats(a,b,comparable_units=kind!='units')
    assert q['status']=='insufficient_evidence' and expected in q['reasons']


def test_two_resolved_displaced_origins_are_not_recentered():
    q=compare_detector_repeats(curve(1),curve(2,edge=9010.),comparable_units=True)
    assert q['status']=='edge_conflict' and q['edge_difference_eV']==10
    assert q['repeat_comparison'] is None


def test_bad_optional_array_does_not_hide_real_gain_difference():
    a,b,d=curve(1),curve(2,scale=.55),curve(3)
    q=compare_detector_repeats(a,b,comparable_units=True,array_control=d,array_relationship='opposite_side')
    assert q['status']=='repeat_amplitude_mismatch'
    assert q['array_comparison']['reason']=='array_acquisition_not_contemporaneous'
