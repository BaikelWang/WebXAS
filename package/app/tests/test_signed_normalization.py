import numpy as np
import pytest
from scipy.special import expit
from xasweb.pro.normalization_check import check_normalization

BASE = dict(pre1=-150., pre2=-30., norm1=150., norm2=700., nnorm=2)


def measured():
    t = np.arange(-160.,751.)
    return t, -0.00003*t + .0015*expit(t/1.5)


def diagnose(t, mu, chosen=None, manual=None, base=BASE):
    return check_normalization(12000.+t,mu,12000.,base,chosen or base,manual or {},None,'recorded-hash')


def test_near_normalization_preserves_defaults_and_clean_white_line():
    t, y = measured()
    assert diagnose(t, y) is None
    assert diagnose(t, y+.008*np.exp(-((t-5)/2.)**2)) is None


def test_remote_curvature_cannot_create_high_k_authority():
    t, y = measured()
    # Curved background changes only well after the local rise.
    far = -.06*np.maximum(t-110,0)**3/700.**3
    c = diagnose(t, y+far)
    assert c['default_fit']['signed_step'] < 0
    assert c['status']=='local_only' and c['output_range_eV']==[11850.,12075.]
    assert c['selected_fit']['signed_step'] == pytest.approx(.0015, rel=1.e-5)
    assert all(q['post_points']>=8 for q in c['local_trials'])
    d = diagnose(t, y+2*far)
    assert d['status']=='local_only' and d['selected_fit']==c['selected_fit']
    assert d['default_fit']!=c['default_fit']


def test_positive_sensitive_wide_step():
    t,y=measured()
    # Gaussian background structure is outside all near-edge points. It moves
    # the distant polynomial's origin intercept with the fit slice.
    far = .0005*np.exp(-((t-450)/90)**2)
    c = diagnose(t,y+far)
    assert c['status']=='local_only' and c['default_fit']['signed_step']>0
    assert 'wide_window_sensitive_step' in c['reasons'] and len(c['wide_trials'])==2


def test_abs_and_manual_window_cannot_force_an_invalid_step():
    t,y=measured();y-=.06*np.maximum(t-110,0)**3/700.**3
    c=diagnose(t,y,BASE,{'nnorm':2})
    assert c['status']=='unresolved' and c['selected_fit']['nnorm']==2
    assert c['local_trials']==[] and c['output_range_eV'] is None
    false=diagnose(t,-.0015*expit(t/1.5))
    assert false['status']=='unresolved' and false['selected_fit'] is None


def test_local_recovery_rejects_missing_and_undersampled_post_regions():
    t,y=measured();y-=.06*np.maximum(t-110,0)**3/700.**3
    keep=(t<39)|(t>64);c=diagnose(t[keep],y[keep])
    assert c['status']=='unresolved'
    # End at +45 eV; choose an actually covered short default and a decreasing
    # residual after a passing edge, so no out-of-range trial may be accepted.
    keep=t<=45;short=dict(BASE,norm1=27.,norm2=44.,nnorm=1)
    c=diagnose(t[keep],y[keep]+.0002*np.maximum(t[keep]-25.,0.),base=short)
    assert c['status']=='unresolved' and c['output_range_eV'] is None



def test_local_fit_cannot_claim_missing_upper_endpoint():
    t,y=measured()
    # Default post-edge line is measured but extrapolates through zero.
    # Both test axes cover virtually all of +25..75, but only one has +75.
    y=y+.0002*np.maximum(t-35.,0.)
    short=dict(BASE,norm1=50.,norm2=73.,nnorm=1)
    for upper in (74.,74.99):
        keep=t<=74
        xx=t[keep].copy(); yy=y[keep].copy()
        xx[-1]=upper
        c=diagnose(xx,yy,base=short)
        assert c['status']=='unresolved' and c['output_range_eV'] is None
        assert c['local_trials'][0]['signed_step'] is None
