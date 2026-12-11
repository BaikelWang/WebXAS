from types import SimpleNamespace
import numpy as np
from scipy.special import expit

from xasweb.pro.spectrum_quality import assessment, measured_domain


def scan(element):
    return SimpleNamespace(id='d',metadata={},element=element,edge='K' if element else None,
                           raw_file=SimpleNamespace(sha256='abc'))


def test_distinct_measured_step_only_yields_a_clue_for_the_supplied_identity():
    x=np.arange(6900.,7750.);y=1.+expit((x-7500.)/2.)
    ds=scan('Fe')
    end,reason,ev=measured_domain(None,None,ds,{},x,y,7112.,None,search_range=[7032.,7192.])
    assert reason=='single_edge_unresolved' and end is None
    clue=ev['single_edge_check']['alternate_transition']
    assert abs(clue['energy_eV']-7500.)<3 and clue['positive_step_windows']>=2
    assert clue['applied_to_processing'] is False
    for a in assessment(ds,x,y,7112.,end,reason,0,len(x),ev):
        assert a['status']=='inconclusive'
        assert all(a['evidence'][k] is None for k in ('e0_eV','k_limit','usable_max_eV'))


def test_flat_or_nearby_feature_never_supplies_an_alternate_edge():
    x=np.arange(6900.,7750.);ds=scan('Fe')
    for y in [np.ones_like(x),1.+expit((x-7210.)/2.)]:
        end,reason,ev=measured_domain(None,None,ds,{},x,y,7112.,None,search_range=[7032.,7192.])
        assert reason=='single_edge_unresolved' and end is None
        assert 'alternate_transition' not in ev['single_edge_check']


def test_unassigned_real_step_is_descriptive_and_has_no_assigned_element():
    x=np.arange(6900.,7750.);y=1.+expit((x-7500.)/2.);ds=scan(None)
    end,reason,ev=measured_domain(None,None,ds,{},x,y,7500.,None)
    rows=assessment(ds,x,y,7500.,end,reason,0,len(x),ev)
    assert '7500.00' in rows[0]['summary'] and '尚待确认' in rows[0]['summary']
    assert all(r['evidence']['edge_assignment']=='unassigned' for r in rows)
    assert all(r['status']=='usable' for r in rows)
    assert 'alternate_transition' not in ev['single_edge_check']
