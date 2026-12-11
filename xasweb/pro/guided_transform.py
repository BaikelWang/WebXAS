"""Reuse identical EXAFS extraction when changing only the Fourier transform."""
from uuid import uuid4
import numpy as np
from .preprocessing import load_array, save_array
from .projects import ProjectError


def retransform(store, project, source, parameters):
    from larch import Group
    from larch.xafs import xftf
    pp=source.model_copy(deep=True)
    k=load_array(store,project.id,source.arrays['k'])
    chi=load_array(store,project.id,source.arrays['chi'])
    if parameters.kmax+parameters.dk/2>k[-1]+1e-10:
        raise ProjectError('ft_coverage','当前 χ(k) 未覆盖完整渐消窗。',source.dataset_id)
    call=next(c for c in pp.resolved_calls if c['operation']=='xftf')['arguments']
    for name in ('kmin','kmax','dk','kweight'):
        call[name]=getattr(parameters,name)
    if 'dk2' in call:call['dk2']=parameters.dk
    g=Group();xftf(k,chi,group=g,**call)
    for name in ('r','chir_mag','chir_re','chir_im','kwin'):
        if name in source.arrays:
            arr=np.asarray(getattr(g,name))
            if not np.all(np.isfinite(arr)):raise ProjectError('ft_nonfinite','变换非有限。')
            pp.arrays[name]=save_array(store,project.id,arr)
    pp.id='pp_'+uuid4().hex
    pp.input_revision=project.revision
    pp.parameters=parameters
    pp.noise=pp.noise.model_copy(update={'processing_revision_id':pp.id})
    pp.metadata['transform_from']=source.id
    pp.metadata.get('background_sensitivity',[]).clear()
    if 'nominal_delta_r' in pp.metadata.get('metrics',{}):
        pp.metadata['metrics']['nominal_delta_r']=float(np.pi/(2*(parameters.kmax-parameters.kmin)))
    return pp


def repeat_support(store, project_id, dataset, snap, params):
    """Compare oscillation RMS to observed repeat scatter. Only a sustained unresolved tail can shorten k."""
    from larch.xafs.xafsutils import ETOK
    if dataset.metadata.get('scan_count',0)<3 or 'scatter' not in dataset.arrays:
        return None
    k=load_array(store,project_id,snap.arrays['k'])
    chi=load_array(store,project_id,snap.arrays['chi'])
    e=load_array(store,project_id,dataset.arrays['energy'])
    sd=load_array(store,project_id,dataset.arrays['scatter'])
    meta=snap.metadata['metrics']
    edge=meta['edge_step']
    if edge<=0:return None
    # Scatter is a measured repeatability proxy, not propagated FEFFIT noise.
    signal_e=(meta['ek0_eV']+k*k/ETOK)-snap.metadata.get('effective_energy_shift_eV',0)
    support=(signal_e>=e[0])&(signal_e<=e[-1])
    scatter=np.interp(signal_e,e,sd)/edge
    bins=[];end=float(params.kmax)
    for upper in np.arange(end, max(5.,params.kmin+params.dk+1), -1):
        use=(k>upper-1)&(k<=upper+1e-9)&support
        if use.sum()<10:break
        noise=float(np.sqrt(np.mean(scatter[use]**2)))
        if noise<=0:break
        ratio=float(np.sqrt(np.mean(chi[use]**2))/noise)
        bins.append({'lo':float(upper-1),'hi':float(upper),'signal_to_scan_scatter':ratio})
    bad=0
    for item in bins:
        if item['signal_to_scan_scatter']>=1:break
        bad+=1
    cutoff=end if bad<2 else max(params.kmin+params.dk+.1,bins[bad-1]['lo'])
    return {'method':'at least three independently declared scans; RMS chi versus measured one-scan SD in consecutive unit k bins',
            'bin_width_Ainv':1.,'minimum_failed_terminal_bins':2,'baseline_kmax':end,'recommended_kmax':float(cutoff),'bins_high_to_low':bins}
