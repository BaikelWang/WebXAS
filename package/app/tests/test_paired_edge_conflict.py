from types import SimpleNamespace
import numpy as np
import pytest

from xasweb.pro import auto_processing as processing, spectrum_quality as quality
from xasweb.pro.projects import ProjectError


class Scan(SimpleNamespace):
    def model_copy(self, *, update):
        return type(self)(**{**vars(self),**update})


@pytest.fixture
def pair(monkeypatch):
    x=np.arange(17800.,18360.); y=1.+np.tanh((x-18000.)/4)
    make=lambda key:Scan(id=key,metadata={'mapping_confirmed':True},
                         raw_file=SimpleNamespace(sha256=key*64))
    sample,control=make('s'),make('r')
    project=SimpleNamespace(id='p',datasets=[sample,control])
    binding={'geometry_controls':{'s':dict(reference_dataset_id='r',relationship='same_material_matched_state',note='comparison')}}
    monkeypatch.setattr(processing,'inspect_input',lambda *args,**kwargs:(x,y))
    return x,y,sample,control,project,binding


@pytest.mark.parametrize('origin,shift', [(17925.,0.),(18043.,0.),(18043.,118.)])
def test_conflict_precedes_single_scan_cutoff_and_manual_origin(monkeypatch,pair,origin,shift):
    x,y,sample,control,project,binding=pair
    def edge(scan,*args):
        return (17925. if scan.id=='s' else 18043.),None,{}
    monkeypatch.setattr(processing,'_edge_prior',edge)
    monkeypatch.setattr(quality,'domain',lambda *args:pytest.fail('Physical cutoff assessed before edge verification'))
    end,reason,ev=quality.measured_domain(None,project,sample,binding,x+shift,y,origin,None,shift)
    assert end is None and reason=='paired_edge_conflict'
    assert ev['edge_difference_eV']==-118. and ev['edge_tolerance_eV']==6.
    assert ev['cutoff_eV'] is None and ev['sample_source_sha256']==sample.raw_file.sha256
    rows=quality.assessment(sample,x+shift,y,origin,end,reason,0,len(x),ev)
    assert all(r['status']=='inconclusive' and r['evidence']['k_limit'] is None and r['evidence']['usable_max_eV'] is None for r in rows)
    assert rows[0]['evidence']['acquired_range_eV']==[x[0]+shift,x[-1]+shift]


def test_reference_estimation_failure_keeps_raw_coordinates_only(monkeypatch,pair):
    x,y,sample,control,project,binding=pair
    def edge(scan,*args):
        if scan.id==control.id:
            raise ProjectError('edge_search_boundary','cannot resolve')
        return 18000.,None,{}
    monkeypatch.setattr(processing,'_edge_prior',edge)
    end,reason,ev=quality.measured_domain(None,project,sample,binding,x,y,18000.,None)
    assert reason=='paired_edge_conflict' and end is None
    assert ev['reference_e0_eV'] is None and ev['edge_difference_eV'] is None
    assert ev['control_error']['code']=='edge_search_boundary'


def test_agreeing_native_measurements_accept_normal_declining_pair(monkeypatch,pair):
    x,y,sample,control,project,binding=pair
    monkeypatch.setattr(processing,'_edge_prior',lambda *args:(18000.,None,{}))
    end,reason,ev=quality.measured_domain(None,project,sample,binding,x,y,18000.,None)
    assert end==x[-1] and reason=='coverage'
    assert ev['edge_check']=='within_tolerance' and ev['status']=='no_sustained_divergence'
