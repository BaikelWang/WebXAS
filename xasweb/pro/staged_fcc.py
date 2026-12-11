"""Freeze a same-scan first-shell calibration before conditional refinement of outer paths."""
from .contracts import ModelRevision
from .projects import ProjectError
from .reports import _verified_snapshot


def stage_fcc_model(template, first_run, model_id, *, outer_disorder=False, cumulant=False):
    """Copy estimates into an explicitly conditional outer-shell model, retaining training identity."""
    _verified_snapshot(first_run)
    bs=first_run.input_snapshot.model.bindings
    if (not first_run.result or first_run.task_state!='succeeded' or not first_run.result.converged or
        len(bs)!=1 or len(bs[0].paths)!=1 or len(template.bindings)!=1 or
        bs[0].dataset_id!=template.bindings[0].dataset_id or bs[0].processing_revision_id!=template.bindings[0].processing_revision_id or
        bs[0].transform!=template.bindings[0].transform or bs[0].noise!=template.bindings[0].noise or
        len(template.bindings[0].paths)<2 or bs[0].paths[0].path_id!=template.bindings[0].paths[0].path_id):
        raise ProjectError('fcc_calibration_scope','Use a converged single-shell calibration from the identical training basis and path.')
    estimates={e.id:e for e in first_run.result.parameters}
    fixed={'amp','de','ss1','dr1'}
    if set(estimates)!=(fixed|({'c3'} if cumulant else set())) or any(e.at_bound for e in estimates.values()):
        raise ProjectError('fcc_calibration_estimates','Calibration estimates must be interior and match the declared first-shell family.')
    model=template.model_dump(mode='json')
    model['id']=model_id
    for node in model['parameters']['nodes']:
        if node['id'] in fixed:
            node.update(kind='fixed',minimum=None,maximum=None,value=estimates[node['id']].value,physical_basis='Conditional on the same-scan first-shell fit '+first_run.id)
    if cumulant:
        model['parameters']['nodes'].append(dict(id='c3',kind='fixed',value=estimates['c3'].value,unit='angstrom3',
            physical_basis='Conditional first-shell third cumulant from staged training fit'))
        model['bindings'][0]['paths'][0]['expressions']['third']='c3'
    if outer_disorder:
        model['parameters']['nodes'].append(dict(id='souter',value=0.001,minimum=0,maximum=.025,unit='angstrom2'))
        for arm in model['bindings'][0]['paths'][1:]:
            arm['expressions']['sigma2']+=' + souter'
    model['notes']+=' First-shell parameters frozen from run '+first_run.id+'; snapshot '+first_run.snapshot_sha256+'. Outer-shell uncertainty is conditional on these estimates; both stages use the same training scan.'
    return ModelRevision.model_validate(model)
