"""Conditional, opt-in model template for an independently identified fcc Cu foil."""
from larch.xafs import feffpath
from larch.xafs.sigma2_models import sigma2_debye

from .contracts import ModelRevision
from .projects import ProjectError, safe_path


def thermal_bindings(store, project, processing, asset_ids, model_temperature, rmax, model_id):
    """Use geometry-specific correlated Debye ratios and independent first/second shell distances."""
    assets={p.id:p for p in project.paths}
    paths=sorted((assets[i] for i in asset_ids),key=lambda p:p.reff)
    if len(paths)<2 or any(p.absorber_element!='Cu' or p.edge!='K' or p.reff>5.12 for p in paths):
        raise ProjectError('fcc_scope','Expected reviewed Cu K paths with effective half-length at most 5.12 A.')
    if (paths[0].nleg,paths[0].degen,paths[1].nleg,paths[1].degen)!=(2,12.,2,6.):
        raise ProjectError('fcc_geometry','First and second fcc Cu shells require N=12 and N=6.')
    if not 0<model_temperature<=600:
        raise ProjectError('fcc_temperature','Provide a positive explicit model temperature up to 600 K.')
    arms=[]
    for p in paths:
        store.read_asset(project.id,p.source_file)
        fp=feffpath(str(store.folder(project.id).joinpath(*safe_path(p.source_file.path).parts)))
        if any(int(atom[1])!=29 for atom in fp._feffdat.geom):
            raise ProjectError('fcc_composition','This model is limited to single-species Cu foils.')
        arms.append(float(sigma2_debye(model_temperature,328.,fp)))
    nodes=[dict(id=n,value=v,minimum=lo,maximum=hi,unit=unit) for n,v,lo,hi,unit in [
        ('amp',.9,.2,1.8,'1'),('de',0,-15,15,'eV'),('dr1',0,-.15,.15,'angstrom'),
        ('ss1',.004,.00001,.035,'angstrom2'),('dr2',0,-.18,.18,'angstrom')]]
    bindings=[]
    for i,(p,disorder) in enumerate(zip(paths,arms)):
        dr='dr1' if i==0 else 'dr2' if i==1 else f'{p.reff/paths[0].reff:.12g}*dr1'
        bindings.append(dict(id=f'path{i+1}',path_id=p.id,expressions=dict(
            s02='amp',e0='de',deltar=dr,sigma2=f'{disorder/arms[0]:.12g}*ss1')))
    return ModelRevision.model_validate(dict(id=model_id,parameters=dict(nodes=nodes),bindings=[
        dict(dataset_id=processing.dataset_id,processing_revision_id=processing.id,noise=processing.noise.model_dump(),
             transform=dict(kmin=3,kmax=11.5,kweight=2,dk=1,rmin=1.45,rmax=rmax),paths=bindings)],
        notes=f'Conditional fcc Cu foil template. N fixed; independent dr1/dr2, other shifts scale with first-shell strain. Debye shape reference T={model_temperature:g} K, theta=328 K, shared fitted disorder scale. Training domain only.'))
