import numpy as np
import pytest

from test_analysis_processing import sample_project
from xasweb.pro.auto_contracts import normalize_intent
from xasweb.pro.auto_preflight import preflight
from xasweb.pro.workflows import run_workflow, _existing_processing
from xasweb.pro.repeat_quality import compare_repeats
from xasweb.pro.projects import ProjectError


def test_baseline_cache_history_and_advanced(tmp_path):
    store,p=sample_project(tmp_path)
    default={'dataset_ids':['sample'],'task':'process','guided_version':2}
    def apply(spec):
        current=store.read(p.id)
        plan=preflight(store,current,spec)
        assert not [x for x in plan['questions'] if x['blocking']]
        before={f['key']:f['value'] for f in plan['guided_settings'][0]['fields']}
        run=run_workflow(store,p.id,spec,current.revision,plan_fingerprint=plan['plan_fingerprint'])
        assert run['state']=='succeeded',run['issues']
        current=store.read(p.id)
        snap=next(x for x in current.processing if x.id==run['processing_ids'][0])
        after={f['key']:f['value'] for f in snap.metadata['parameter_selection']}
        assert before==after
        return current,snap
    p,baseline=apply(default)
    assert p.processing[-1].metadata['automation_sensitivity']['source_processing_id']==baseline.id
    assert baseline.metadata['metrics']['e0_method']!='user supplied'
    p,manual=apply({**default,'dataset_overrides':{'sample':{'rbkg':1.18}}})
    assert baseline.id!=manual.id
    assert next(f for f in manual.metadata['parameter_selection'] if f['key']=='rbkg')['source']=='手动指定'
    p,restored=apply(default)
    assert restored.id==baseline.id and p.metadata['active_processing_ids']['sample']==baseline.id
    plotted=run_workflow(store,p.id,{'dataset_ids':['sample'],'task':'plot'},p.revision)
    assert plotted['processing_ids']==[baseline.id]
    reopened=store.import_archive(store.export(p.id))
    assert _existing_processing(store,reopened,reopened.datasets[0]).id==baseline.id


def test_manual_window_dependent_order_and_refusal(tmp_path):
    store,p=sample_project(tmp_path)
    value={'guided_version':2,'dataset_ids':['sample'],'task':'xanes','dataset_overrides':{'sample':{'norm1':80,'norm2':105}}}
    plan=preflight(store,p,value)
    fields={r['key']:r for r in plan['guided_settings'][0]['fields']}
    assert fields['nnorm']['value']==0 and fields['norm2']['source']=='手动指定'
    bad={**value,'dataset_overrides':{'sample':{'pre1':-9999}}}
    invalid=preflight(store,p,bad)
    assert any(q['blocking'] and q['code']=='preedge_coverage' for q in invalid['questions'])
    assert preflight(store,p,value)['plan_fingerprint']!=invalid['plan_fingerprint']
    with pytest.raises(ValueError):
        normalize_intent({**value,'dataset_overrides':{'foreign':{'e0':5}}})


def test_chi_preview_and_repeats(tmp_path):
    store,p=sample_project(tmp_path,'chi')
    normal={'dataset_ids':['sample'],'task':'process','guided_version':2}
    items=preflight(store,p,normal)['guided_settings'][0]['fields']
    assert {f['key'] for f in items}=={'kmin','kmax','kweight','dk'}
    assert any(q['code']=='chi_overrides' for q in preflight(store,p,{**normal,'dataset_overrides':{'sample':{'e0':7000}}})['questions'])
    x=np.linspace(-5,5,401);y=1/(1+np.exp(-x))
    assert compare_repeats([x,x],[y,y*1.001],{'energy':x})['max_pair_normalized_rms'] < 1e-10
    with pytest.raises(ProjectError,match='跃迁幅度比'):
        compare_repeats([x,x],[y,3*y],{'energy':x})


def test_fourier_edits_reuse_extraction(tmp_path):
    store,p=sample_project(tmp_path)
    spec={'dataset_ids':['sample'],'task':'process','guided_version':2}
    first=run_workflow(store,p.id,spec,p.revision)
    p=store.read(p.id);base=next(s for s in p.processing if s.id==first['processing_ids'][0])
    edited=run_workflow(store,p.id,{**spec,'dataset_overrides':{'sample':{'kweight':3}}},p.revision)
    p=store.read(p.id);change=next(s for s in p.processing if s.id==edited['processing_ids'][0])
    assert change.metadata['transform_from']==base.id and change.arrays['chi']==base.arrays['chi']
    assert change.arrays['chir_mag']!=base.arrays['chir_mag'] and change.parameters.kweight==3


def test_repeat_signal_support_rejects_only_sustained_tail(monkeypatch):
    import types
    from xasweb.pro import guided_transform as gt
    from larch.xafs.xafsutils import ETOK
    k=np.arange(0,15.05,.05);e=8000+k*k/ETOK
    data={'k':k,'chi':np.where(k<8,1.,0.01),'E':e,'SD':np.full_like(k,.2)}
    monkeypatch.setattr(gt,'load_array',lambda store,pid,ref:data[ref])
    d=types.SimpleNamespace(metadata={'scan_count':3},arrays={'energy':'E','scatter':'SD'})
    pp=types.SimpleNamespace(arrays={'k':'k','chi':'chi'},metadata={'metrics':{'ek0_eV':8000.,'edge_step':1}})
    params=types.SimpleNamespace(kmin=2.,kmax=12.,dk=1.)
    assert gt.repeat_support(None,'p',d,pp,params)['recommended_kmax']==8
    d.metadata['scan_count']=2
    assert gt.repeat_support(None,'p',d,pp,params) is None
