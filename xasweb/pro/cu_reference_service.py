"""Adapter for registered Cu standards, restricted to the corresponding native training models."""
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np
from larch.xafs import feffpath, path2chi
from larch.xafs.xafsutils import ETOK

from .cu_reference_prediction import room_temperature_prediction
from .fcc_cu import thermal_bindings
from .larch_adapter import validate_snapshot, _processing_identity
from .preprocessing import load_array
from .projects import ProjectError, safe_path
from .reports import _verified_snapshot, _run
from .staged_fcc import stage_fcc_model

ROOT=Path(__file__).parent
BANK_SHA='7e371169517e9a3689da70308e7d71b1d25c0a5465b10444af8dd1ff79540d90'

PROTOCOL_SHA='b4d70b502a55796062ca7c769a8eeddbadb1282b9439c175d98a44e3aa3ea4e6'

def require(ok,code,reason):
    if not ok:
        raise ProjectError(code,reason)

def issue_reference_forecast(store,project_id,run_id,facility_group,temp,temperature_basis):
    bank_bytes=(ROOT/'cu_reference_bank.json').read_bytes()
    require(sha256(bank_bytes).hexdigest()==BANK_SHA,'cu_reference_bank','Reference calibration digest differs from the registered version.')
    bank=json.loads(bank_bytes)
    protocol_bytes=(ROOT/'cu_reference_protocol.json').read_bytes()
    require(sha256(protocol_bytes).hexdigest()==PROTOCOL_SHA,'cu_reference_protocol','Reference protocol digest differs from registration.')
    protocol=json.loads(protocol_bytes)
    require(temperature_basis=='reported_sample_temperature' or temp==300,'cu_reference_temperature','Unknown or nominal room temperature uses the registered 300 K thermal assumption.')
    p=store.read(project_id);run=_run(p,run_id);_verified_snapshot(run)
    s=run.input_snapshot
    require(run.task_state=='succeeded' and run.result and run.result.converged and not any(v.at_bound for v in run.result.parameters),
            'cu_reference_fit','A converged interior fit is required.')
    require(len(s.model.bindings)==1 and len(s.processing)==1 and len(s.datasets)==1,'cu_reference_fit','A single native Cu foil fit is required.')
    pp=s.processing[0];ds=s.datasets[0];bind=s.model.bindings[0]
    require(ds.element=='Cu' and ds.edge=='K' and ds.kind=='mu' and bind.dataset_id==ds.id and bind.processing_revision_id==pp.id,
            'cu_reference_fit','Expected a preidentified Cu K-edge absorption training scan.')
    _processing_identity(ds,pp)
    require(bind.transform.model_dump()==protocol['transform'] and pp.parameters.model_dump(exclude={'e0'})==protocol['processing_except_e0'] and (pp.mask is None or np.all(load_array(store,p.id,pp.mask))) and not pp.calibration_id and bind.noise.source=='engine_estimate',
            'cu_reference_protocol','The archived calibration requires the original raw-cut and wide-window fit protocol.')
    energy=load_array(store,p.id,pp.arrays['energy'])
    ek0=pp.metadata['metrics']['ek0_eV']
    require(energy.min()<=ek0-150 and 12<=np.sqrt((max(energy)-ek0)*ETOK)<=12.35001,'cu_reference_protocol','Expected raw training observations truncated near 12.35 inverse angstrom.')
    assets={v.id:v for v in s.paths};arm_sha=[assets[v.path_id].source_file.sha256 for v in bind.paths]
    n=len(arm_sha);require(n in (1,13) and arm_sha==protocol['path_sha256'][:n] and all(a.enabled for a in bind.paths),
            'cu_reference_paths','The exact registered Cu FEFF path library is required.')
    names={v.id:v.kind for v in s.model.parameters.nodes}
    if n==1:
        family='s1'
        expected_limits={'amp':(.2,1.8),'de':(-15.,15.),'dr1':(-.15,.15),'ss1':(.00001,.035)}
        require({n.id:(n.minimum,n.maximum) for n in s.model.parameters.nodes}==expected_limits,'cu_reference_model','Calibration parameter bounds differ from registration.')
        require(names==dict.fromkeys(['amp','de','dr1','ss1'],'free') and bind.paths[0].expressions==dict(s02='amp',e0='de',deltar='dr1',sigma2='ss1'),'cu_reference_model','First-shell expression or parameter family differs.')
    else:
        family='staged'
        match=re.search(r'First-shell parameters frozen from run (run_[0-9a-f]+); snapshot ([0-9a-f]{64})\.',s.model.notes)
        require(bool(match),'cu_reference_model','The staged fit must identify its first-shell calibration.')
        one=_run(p,match[1]);require(one.snapshot_sha256==match[2],'cu_reference_model','First-shell calibration digest mismatch.')
        template=thermal_bindings(store,p,pp,[a.path_id for a in bind.paths],temp,5.10,'reference_template')
        rebuilt=stage_fcc_model(template,one,'reference_verify')
        require(bind==rebuilt.bindings[0] and s.model.parameters==rebuilt.parameters,
                'cu_reference_model','Stored parameter and path expressions differ from the registered staged template.')
    compiled=validate_snapshot(s)
    values=compiled.path_values(overrides={v.id:v.value for v in run.result.parameters if v.id in compiled.free_ids})
    grid=np.arange(0,15.001,.05);model=np.zeros_like(grid)
    for arm in bind.paths:
        asset=assets[arm.path_id];store.read_asset(project_id,asset.source_file)
        fp=feffpath(str(store.folder(project_id).joinpath(*safe_path(asset.source_file.path).parts)),**values[arm.id])
        require(fp._feffdat.k[-1]>=np.sqrt(max(0,grid[-1]**2-values[arm.id].get('e0',0)*ETOK)),
                'cu_reference_paths','A scattering path lacks high-k support.')
        path2chi(fp,k=grid);model+=fp.chi
    mask=grid>=12.5;model=model[mask]*grid[mask]**2
    data=room_temperature_prediction(model,facility_group,bank,family)
    data.update(k_Ainv=grid[mask].tolist(),raw_physics_k2chi=model.tolist(),family=family,
                bank_sha256=BANK_SHA,run_snapshot=run.snapshot_sha256,facility_group=facility_group,
                facility_basis='user_declared',temperature_basis=temperature_basis,temperature_for_model_K=temp,
                population_interval_validated=False,unknown_structure_selection_validated=False,
                target_observations_scored=False,external_reference_score_required=True)
    return data
