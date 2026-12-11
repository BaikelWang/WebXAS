"""Engine-level checks independent of the blind measurements."""
import numpy as np
from xasweb.pro.component_evidence import assess_component
from xasweb.pro.spectrum_quality import domain, selected_rows
from xasweb.models import Mapping


def test_sustained_loss_single_spike_and_native_gap():
    energy=np.linspace(6900,7500,1201)
    response=1/(1+np.exp(np.clip((7010-energy)/2,-100,100)))
    x,y=energy,response.copy()
    y[np.searchsorted(x,7140)]=0
    end,reason=domain(x,y,7010.)
    assert reason=='coverage' and end==x[-1]
    y[x>=7140]=0.08
    end,reason=domain(x,y,7010.)
    assert reason=='unstable_postedge' and 7125<=end<=7155
    keep=(x<=7150)|(x>=7230)
    end,reason=domain(x[keep],response[keep],7010.)
    assert (end,reason)==(7150,'sampling_gap')


def test_mask_uses_only_declared_channels():
    table=np.array([[1.,2.,9.],[2.,np.nan,3.],[3.,4.,np.nan]])
    assert selected_rows(table,Mapping(energy=0,signal=1)).tolist()==[True,False,True]


def test_target_omission_positive_negative_and_unidentifiable():
    energy=np.linspace(0,180,361)
    a=1/(1+np.exp((47-energy)/2))
    b=1/(1+np.exp((56-energy)/2))+.22*np.exp(-((energy-70)/5)**2)
    refs=[(energy,a),(energy,b)]
    ids=['reference_a','reference_b']
    window=(energy>=20)&(energy<=125)
    for y,expect in [(a,'supported'),(b,'not_supported')]:
        row=assess_component(ids[0],ids,'sample',energy[window],y[window],refs,0,True,[])
        assert row['status']==expect and len(row['evidence']['sensitivity'])==5
    bad=assess_component(ids[0],ids,'sample',energy[window],a[window],refs,0,True,['reference_collinearity'])
    assert bad['status']=='inconclusive'
