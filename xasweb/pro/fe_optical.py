"""Batch-paired Fe K-edge transmission LCF with explicit optical loading and a smooth matrix."""
import numpy as np
from scipy.optimize import lsq_linear

from ..ingest import parse_ascii
from .preprocessing import load_array, save_array
from .projects import ProjectError

def _binned_depth(store, project_id, dataset, revision):
    mapping=dataset.mapping
    if dataset.kind!='mu' or (dataset.element,dataset.edge)!=('Fe','K') or mapping.mode!='transmission':
        raise ProjectError('optical_input','Fe K-edge incident and transmitted counts are required.',dataset.id)
    if revision.metadata.get('external_plot_only') or revision.metadata.get('source_sha256')!=dataset.raw_file.sha256:
        raise ProjectError('optical_provenance','A verified raw-count processing revision is required.',dataset.id)
    content=store.read_asset(project_id,dataset.raw_file)
    table,_=parse_ascii(content.decode('utf-8-sig'))
    if revision.mask is not None:
        mask=load_array(store,project_id,revision.mask).astype(bool)
        if len(mask)!=len(table):
            raise ProjectError('optical_mask','The revision mask does not match the raw spectrum.',dataset.id)
        table=table[mask]
    energy=table[:,mapping.energy] * (1000 if mapping.energy_unit=='keV' else 1)
    energy=energy+float(revision.metadata.get('effective_energy_shift_eV',0))
    i0=table[:,mapping.reference];it=table[:,mapping.signal]
    if min(len(energy),len(i0),len(it))<50 or np.any(np.diff(energy)<=0) or np.any(i0<=0) or np.any(it<=0):
        raise ProjectError('optical_counts','Positive incident/transmitted counts and increasing energies are required.',dataset.id)
    if energy[0]>6962 or energy[-1]<7462:
        raise ProjectError('optical_support','Measured support must include 6962–7462 eV.',dataset.id)
    keep=(energy>=6900)&(energy<=7500)
    energy=energy[keep];i0=i0[keep];it=it[keep]
    bin_index=np.floor((energy-7112)/4).astype(int)
    bins,inverse=np.unique(bin_index,return_inverse=True)
    centers=np.bincount(inverse,weights=energy)/np.bincount(inverse)
    depth=np.log(np.bincount(inverse,weights=i0)/np.bincount(inverse,weights=it))
    if not np.isfinite(depth).all() or np.any(np.diff(bins[(centers>=6962)&(centers<=7462)])!=1):
        raise ProjectError('optical_gaps','The normalization and fitting intervals require complete 4 eV bins.',dataset.id)
    return bins,centers,depth

def _reference_jump(e,y):
    pre=(e>=6962)&(e<=7082);post=(e>=7212)&(e<=7462)
    if pre.sum()<4 or post.sum()<4:
        raise ProjectError('optical_step_support','Each reference needs measured support for both edge-step regressions.')
    before=np.polynomial.Polynomial.fit(e[pre]-7112,y[pre],1).convert().coef[0]
    after=np.polynomial.Polynomial.fit(e[post]-7112,y[post],1).convert().coef[0]
    if not np.isfinite(after-before) or after<=before:
        raise ProjectError('optical_step','Reference edge steps must be positive.')
    return float(after-before)

def fit_optical(store,project,sample,references,options,conditions):
    if set(options)!={'preset'}:
        raise ProjectError('optical_options','This fixed raw optical-depth preset has no per-sample parameter overrides.')
    if len(references)!=2 or len({sample.dataset_id,*[p.dataset_id for p in references]})!=3:
        raise ProjectError('optical_references','Two distinct co-measured Fe oxide references are required.')
    if conditions.get('reference_applicability_confirmed') is not True or not str(conditions.get('reference_applicability_note','')).strip():
        raise ProjectError('optical_applicability','Record the two references and their batch and preparation match.')
    targets={d.id:d for d in project.datasets}
    revisions=[sample,*references]
    raw=[_binned_depth(store,project.id,targets[p.dataset_id],p) for p in revisions]
    # Independent files may span different outer ranges; align only the required bins.
    target_bins,e,y=raw[0]
    use=((e>=6992)&(e<=7082))|((e>=7142)&(e<=7432))
    out_bins=target_bins[use];grid=e[use];data=y[use]
    refs=[];jumps=[]
    for bins,energy,depth in raw[1:]:
        jump=_reference_jump(energy,depth)
        indices=np.searchsorted(bins,out_bins)
        if np.any(indices>=len(bins)) or not np.array_equal(bins[indices],out_bins) or np.max(abs(energy[indices]-grid))>0.05:
            raise ProjectError('optical_grid','Co-measured references must share bin energies within 0.05 eV.')
        refs.append(depth[indices]/jump);jumps.append(jump)
    design=np.column_stack((*refs,np.ones(len(grid)),(7112/grid)**3-1))
    scaled=design/np.linalg.norm(design,axis=0)
    rank=int(np.linalg.matrix_rank(scaled));cond=float(np.linalg.cond(scaled))
    if rank<4 or not np.isfinite(cond) or cond>1e6:
        raise ProjectError('optical_nonidentifiable','The two reference loadings and smooth background cannot be identified.')
    fit=lsq_linear(design,data,bounds=([0,0,-np.inf,-np.inf],np.inf),method='bvls')
    if not fit.success or sum(fit.x[:2])<=1e-12:
        raise ProjectError('optical_loading','Positive sample absorption loading could not be established.')
    coef=fit.x[:2]/sum(fit.x[:2]);model=design@fit.x
    arrays={'energy':grid,'data':data,'model':model,'residual':data-model}
    return {'preset':options['preset'],'dataset_id':sample.dataset_id,
            'processing_ids':[p.id for p in revisions],'reference_ids':[p.dataset_id for p in references],
            'coefficients':coef.tolist(),'coefficient_label':'conditional fraction of absorbing Fe atoms',
            'interpretation_scope':{'quantity':'conditional_Fe_atom_fraction','mass_fraction':'requires independent phase identity and stoichiometry'},
            'constraints':{'nonnegative':True,'sum_to_one':True,'energy_shifts':False},
            'window_eV':[6992,7432],'fit_intervals_eV':[[6992,7082],[7142,7432]],'normalization_ordinate':'raw_transmission_optical_depth',
            'applicability_note':conditions['reference_applicability_note'],'alternatives':[],
            'engine':{'solver':'scipy.optimize.lsq_linear (BVLS)','validation_level':'historical Fe oxide mixtures only','objective':'4 eV incident and transmitted count sums, log-ratio optical depth, batch-paired edge-jump-scaled references, free constant and smooth E^-3 background'},
            'diagnostics':{'rms':float(np.sqrt(np.mean((data-model)**2))),'matrix_rank':rank,'condition_number':cond,
                'near_collinear':False,'reference_steps':jumps,'raw_loadings':fit.x[:2].tolist(),'background_constant':float(fit.x[2]),'background_Eminus3':float(fit.x[3]),
                'coefficient_at_boundary':(coef<1e-6).tolist(),'uncertainty':'not_estimated'},
            'warnings':['Requires matched transmission geometry, comparable standards and comparable Fe edge jump per absorbing atom. Nuisance coefficients do not identify absolute matrix composition.'],
            'arrays':{name:save_array(store,project.id,value).model_dump(mode='json') for name,value in arrays.items()}}
