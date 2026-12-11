"""Score a stored single-spectrum fit outside its raw training support."""

import numpy as np
from larch.xafs import feffpath, path2chi
from larch.xafs.xafsutils import ETOK

from .larch_adapter import _processing_identity, validate_snapshot
from .preprocessing import load_array
from .projects import ProjectError, safe_path
from .reports import _run, _verified_snapshot


def require(ok, code, message):
    if not ok:
        raise ProjectError(code, message)


def score_holdout(store, project_id, run_id, target_processing_id, kmin, kmax, kweight=2):
    project = store.read(project_id)
    run = _run(project, run_id)
    _verified_snapshot(run)
    spec = run.input_snapshot
    require(run.task_state == 'succeeded' and run.result and run.result.converged,
            'holdout_fit', 'A converged training fit is required.')
    require(len(spec.model.bindings) == 1 and len(run.result.datasets) == 1,
            'holdout_scope', 'This validation supports one measured training spectrum per fit.')
    bound = spec.model.bindings[0]
    train = next(p for p in spec.processing if p.id == bound.processing_revision_id)
    target = next((p for p in project.processing if p.id == target_processing_id), None)
    require(target and target.id != train.id and target.dataset_id != train.dataset_id,
            'holdout_target', 'Use a separate full-spectrum reduction of the same measurement.')
    train_ds = next(d for d in spec.datasets if d.id == train.dataset_id)
    target_ds = next(d for d in project.datasets if d.id == target.dataset_id)
    for d,p in [(train_ds,train),(target_ds,target)]:
        _processing_identity(d,p)
        store.read_asset(project_id,d.raw_file)
        require(d.kind=='mu' and {'energy','mu','k','chi'} <= p.arrays.keys(),
                'holdout_input', 'Holdout validation requires measured absorption and an EXAFS reduction.')
    require((train_ds.element,train_ds.edge)==(target_ds.element,target_ds.edge) and
            train.parameters == target.parameters and train.calibration_id == target.calibration_id,
            'holdout_reduction','Training and target must use the same declared element, edge and reduction recipe.')
    read = lambda p, name: load_array(store, project_id, p.arrays[name])
    e, full_e = read(train,'energy'), read(target,'energy')
    train_mu, full_mu = read(train,'mu'), read(target,'mu')
    require(len(e)<len(full_e) and np.array_equal(e,full_e[:len(e)]) and
            np.array_equal(train_mu,full_mu[:len(e)]), 'holdout_source',
            'Training energy and measured absorption must be an exact leading subset of the scoring scan.')
    # Persisted pre-processing arrays retain the full raw energy support for each reduction.
    ek0=train.metadata['metrics']['ek0_eV']
    require(ek0==target.metadata['metrics']['ek0_eV'], 'holdout_origin','The two k origins differ.')
    kraw=np.sqrt(np.maximum(full_e-ek0,0)*ETOK)
    k=read(target,'k')
    require(target.parameters.bkg_kmax is None or target.parameters.bkg_kmax>=kmax,
            'holdout_background_support','Evaluation extends beyond the declared background reduction domain.')
    require(0 < kmin < kmax <= min(k[-1],kraw[-1]) and kmin > kraw[len(e)-1] and
            kmin > bound.transform.kmax + bound.transform.dk/2,
            'holdout_overlap','The full evaluation window must lie on measured support above training and its taper.')
    outer=np.searchsorted(kraw,[kmin,kmax])
    steps=np.diff(kraw[max(0,outer[0]-1):min(len(kraw),outer[1]+1)])
    require(len(steps)>=4 and np.max(steps)<=3*np.median(steps),'holdout_gap',
            'Measured evaluation support has a gap or too few observations.')
    use=(k>=kmin)&(k<=kmax)
    require(use.sum()>=3,'holdout_grid','Too few evaluation grid points.')
    compiled=validate_snapshot(spec)
    estimates={p.id:p.value for p in run.result.parameters if p.id in compiled.free_ids}
    require(set(estimates)==set(compiled.free_ids), 'holdout_parameters','Stored free-parameter estimates are incomplete.')
    parameters=compiled.path_values(overrides=estimates)
    assets={p.id:p for p in spec.paths}
    # Evaluate from k=0 so Larch's first-grid-point convention never touches the heldout interval.
    high=np.flatnonzero(use)[-1]+1
    predicted=np.zeros(high)
    for binding in bound.paths:
        if not binding.enabled:
            continue
        asset=assets[binding.path_id]
        store.read_asset(project_id,asset.source_file)
        fp=feffpath(str(store.folder(project_id).joinpath(*safe_path(asset.source_file.path).parts)),
                    **parameters[binding.id])
        max_q=np.sqrt(max(0,k[high-1]**2-parameters[binding.id].get('e0',0)*ETOK))
        require(fp._feffdat.k[-1]>=max_q, 'holdout_feff_support','FEFF path does not cover this evaluation energy.')
        path2chi(fp,k=k[:high]); predicted+=fp.chi
    training_result=run.result.datasets[0]
    train_k=load_array(store,project_id,training_result.arrays['k'])
    train_fit=load_array(store,project_id,training_result.arrays['model_chi'])
    require(len(train_k)<=high and np.array_equal(k[:len(train_k)],train_k) and
            np.allclose(train_fit,predicted[:len(train_fit)],rtol=1e-8,atol=1e-10),
            'holdout_replay','Fixed path parameters did not reproduce the original training prediction.')
    grid=k[use]; observed=read(target,'chi')[use]; model=predicted[use[:high]]
    residual=(observed-model)*grid**kweight
    return {'run_id':run.id,'training_snapshot_sha256':run.snapshot_sha256,'target_processing_id':target.id,
            'training_raw_sha256':train_ds.raw_file.sha256,'target_raw_sha256':target_ds.raw_file.sha256,
            'training_k_support_max':float(kraw[len(e)-1]),'window_Ainv':[kmin,kmax],
            'measured_holdout_rows':int(np.count_nonzero((kraw>=kmin)&(kraw<=kmax))),
            'kweight':kweight,'k':grid.tolist(),'observed_chi':observed.tolist(),'model_chi':model.tolist(),
            'weighted_residual':residual.tolist(),'rms':float(np.sqrt(np.mean(residual**2))),
            'training_background':'fit only on truncated measurement','scoring_target':'full-scan reduction of same measurement',
            'refitted_on_target':False,'validation_scope':'within_scan_conditional_prediction'}
