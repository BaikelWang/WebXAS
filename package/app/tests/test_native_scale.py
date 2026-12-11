import numpy as np
from scipy.special import expit

from xasweb.pro.native_scale import _line, _noise, early_support, native_scale

E0=9000.
BASE=dict(pre1=-130.,pre2=-25.,norm1=140.,norm2=420.,nnorm=2)


def fixture(t, sigma=0):
    x=E0+t
    y=.30-.018*t+expit(t/1.1)
    if sigma:
        y+=np.random.default_rng(41).normal(0,sigma,len(x))
    return x,y


def shape():
    return dict(status='supported',signal_scatter=.01,positive_step_windows=3,
                preedge_slope_per_eV=-.018,preedge_level_at_origin=.30,
                step_estimates=[{'positive':True,'step_signal':1.} for _ in range(3)])


def check(x,y,s=None,kw=None):
    c=dict(BASE,**(kw or {}))
    return native_scale(x,y,E0,BASE,c,kw or {},s or shape(),'source')


def test_single_channel_native_scatter_source_units_and_seeded_noise():
    t=np.arange(-150.,450.,.5)
    x,y=fixture(t,.34)
    result=check(x,y)
    assert result['status']=='descriptive_only'
    assert result['selected_fit'] is None and result['native_signal_units'] is True
    assert all(b['native_triplets']>=6 and b['fraction_of_step']>.15 for b in result['native_noise_bands'])
    shifted=check(x,2*y)
    direct=_noise(x,2*y,E0)
    np.testing.assert_allclose([b['scatter'] for b in direct],2*np.array([b['scatter'] for b in result['native_noise_bands']]))
    assert result['pre_edge_line']['pre_points']>=5


def test_equal_bin_line_ignores_unequal_measurement_density():
    t=np.r_[np.arange(-140.,310.,1.),np.arange(107.01,109.,.015)]
    t.sort();x,y=fixture(t)
    ordinary=_line(*fixture(np.arange(-140.,310.,1.)),E0,75.,270.)
    dense=_line(x,y,E0,75.,270.)
    assert ordinary['bins']==dense['bins'] and dense['native_points']>ordinary['native_points']
    assert abs(ordinary['intercept_at_e0']-dense['intercept_at_e0'])<1.e-10
    kept=(t<115)|(t>175)
    assert _line(x[kept],y[kept],E0,75.,270.) is None


def test_positive_model_with_incomplete_measured_step_requires_check():
    t=np.arange(-150.,450.,.5);x,y=fixture(t)
    assert check(x,y) is None
    s=shape();s['positive_step_windows']=2;s['step_estimates'][2]={'positive':False,'step_signal':-.01}
    result=check(x,y,s)
    assert result['status']=='local_only' and len(result['continuum_trials'])==3
    assert result['reasons']==['incomplete_local_step_support']
    kept=t<=100;unqualified=check(x[kept],y[kept],s)
    assert unqualified['status']=='descriptive_only' and unqualified['output_range_eV'][1]<=E0+65.


def test_short_domain_review_never_bridges_an_energy_gap_or_another_edge():
    t=np.arange(-150.,450.,.5);x,y=fixture(t,.005);shape0=shape()
    assert early_support(x,y,E0,E0+28.,shape0)['continuum_supported']
    k=(t<=265)|(t>=315)
    assert not early_support(x[k],y[k],E0,E0+28.,shape0)['continuum_supported']
    k=t<=250
    assert not early_support(x[k],y[k],E0,E0+28.,shape0)['continuum_supported']
    assert early_support(x,y,E0,E0+15.,shape0) is None


def test_manual_uncorroborated_setting_is_retained_for_review():
    t=np.arange(-150.,450.,.5);x,y=fixture(t,.28)
    r=check(x,y,kw={'norm1':35.,'norm2':85.,'nnorm':1})
    assert r['status']=='descriptive_only'
    assert all(r['requested_fit'][k]==v for k,v in {'norm1':35.,'norm2':85.,'nnorm':1}.items())
    assert r['selected_fit'] is None and r['manual_fields']==['nnorm','norm1','norm2']
