import numpy as np
import pytest
from scipy.special import expit
from xasweb.ingest import construct_mu
from xasweb.models import Mapping
from xasweb.pro.auto_processing import finite_find_e0
from xasweb.pro.single_edge import check_single_edge


@pytest.mark.parametrize('shape',['noise','weak','noise_ramp','impulse','smooth_continuum','white','multi','coarse'])
def test_measured_step_and_location_on_noise_and_structured_spectra(shape):
    x=9000.+np.arange(-130.,240.)
    for seed in range(12):
        noise=np.random.default_rng(seed).normal(0.,.10,len(x));dx=x-9000.
        if shape=='noise':y=noise
        elif shape=='weak':y=.025*expit(dx/2)+noise
        elif shape=='noise_ramp':y=.0008*dx+noise
        elif shape=='impulse':y=.0001*dx+.0005*noise+2.*(abs(dx)<.5)
        elif shape=='smooth_continuum':y=1.-.0004*dx
        elif shape=='white':y=expit(dx/1.2)+3.*np.exp(-((dx-4.)/2.)**2)+.02*noise
        elif shape=='multi':y=.9*expit(dx/1.3)+.4*expit((dx-14.)/2.)+np.exp(-((dx-9)/1.4)**2)+.02*noise
        else:y=expit(dx/3)+.02*noise
        xx=x[::4] if shape=='coarse' else x
        yy=y[::4] if shape=='coarse' else y
        near=abs(xx-9000.)<80
        try:
            e0=finite_find_e0(xx[near],yy[near],full_energy=xx)[0]
        except ValueError:
            e0=None
        result=check_single_edge(xx,yy,e0)
        assert (result['status']=='supported')==(shape in ('white','multi','coarse')), (seed,shape,result['reasons'])
        assert len(result['raw_near_edge_points'])<=160


def test_hole_at_edge_is_not_filled_by_the_diagnostic():
    x=9000.+np.arange(-100.,101.); y=1.+expit((x-9000.)/2.)
    valid=abs(x-9000.)>13.
    r=check_single_edge(x[valid],y[valid],9000.)
    assert r['reasons']==['edge_sampling_gap'] and not r['scale_eV']


def test_insufficient_context_and_absent_candidate_are_not_physical_cutoffs():
    x=np.arange(8995.,9033.);y=expit((x-9000.)/2.)
    assert check_single_edge(x,y,9000.)['reasons']==['insufficient_context']
    r=check_single_edge(x,y,None)
    assert r['reasons']==['no_measured_candidate'] and r['candidate_e0_eV'] is None


def test_ev_and_kev_produce_equivalent_raw_coordinate_and_signal_checks():
    x=8000.+np.arange(-80.,91.);y=.2+expit((x-8000.)/2.)
    checks=[]
    for scale,unit in [(1.,'eV'),(1000.,'keV')]:
        table=np.column_stack((x/scale,y))
        o,mu,_=construct_mu('',Mapping(energy=0,signal=1,mode='mu',energy_unit=unit),table_header=(table,[]))
        checks.append(check_single_edge(o,mu,8000.))
    a,b=checks;assert a['status']==b['status']=='supported'
    assert np.allclose(a['peak_eV'],b['peak_eV'],atol=.25)
    assert abs(a['positive_step_windows']-b['positive_step_windows'])==0
