"""Check hypotheses already bound to these observations against the frozen fit gates."""
from .auto_models import eligible_fit_calibrations, transform_model, validate_information
from .larch_adapter import build_fit_spec, validate_fit_input
from .parameters import compile_model
from .projects import ProjectError


def models(store, project, intent):
    selected = set(intent.dataset_ids)
    datasets = {d.id:d for d in project.datasets}
    processing = {p.id:p for p in project.processing}
    paths = {p.id:p for p in project.paths}
    accepted, rejected = [], []
    for original in project.models:
        if {b.dataset_id for b in original.bindings} != selected:
            continue
        if 'Derived automatically from ' in original.notes and original.id != intent.model_id:
            continue
        try:
            if intent.processing_overrides or any(intent.dataset_overrides.values()):
                raise ProjectError('model_processing_override', '请保存采用新预处理设置的模型。')
            candidate = transform_model(original, intent.fit.get('transform_overrides'))
            checked = project.model_copy()
            checked.models = [candidate if m.id==original.id else m for m in project.models]
            spec = build_fit_spec(checked, candidate.id)
            compiled = compile_model(candidate, spec.paths)
            for problem in compiled.diagnostics:
                if problem['severity']=='error':
                    raise ProjectError(problem['code'], problem['message'])
            nind = validate_information(candidate, compiled)
            bindings = []
            for binding in candidate.bindings:
                did = binding.dataset_id
                pp = processing[binding.processing_revision_id]
                if pp.metadata.get('external_plot_only') or intent.calibration_ids.get(did, pp.calibration_id)!=pp.calibration_id:
                    raise ProjectError('model_processing_override', '需核对所绑定处理版本及校准。', did)
                validate_fit_input(store, project.id, datasets[did], pp, binding, intent.fit.get('noise'))
                t = binding.transform
                used = []
                for pb in binding.paths:
                    if not pb.enabled:
                        continue
                    p = paths[pb.path_id]
                    store.read_asset(project.id, p.source_file)
                    if t.kmin-t.dk/2 < p.k_min or t.kmax+t.dk/2 > p.k_max:
                        raise ProjectError('path_coverage', '所选渐变窗超出了 FEFF 路径的 k 范围。', p.id)
                    used.append({'id':p.id, 'absorber':p.absorber_element, 'edge':p.edge,
                                 'structure_id':p.structure_id, 'sha256':p.source_file.sha256,
                                 'reff_A':p.reff, 'degen':p.degen, 'nleg':p.nleg,
                                 's02':pb.expressions.get('s02'), 'amplitude':pb.amplitude_semantics})
                bindings.append({'dataset_id':did,'processing_id':pp.id,'transform':t.model_dump(),
                                 'paths':used,'conditions':datasets[did].conditions})
            keep, _ = eligible_fit_calibrations(spec)
            accepted.append({'key':original.id,'label':original.title,'notes':original.notes,
                             'bindings':bindings,'n_independent':nind,'n_parameters':len(compiled.free_ids),
                             's02_eligible':[c.id for c in keep if c.kind=='s02']})
        except (ValueError, RuntimeError) as exc:
            rejected.append({'key':original.id,'reason':str(exc),'code':getattr(exc,'code','model_invalid')})
    return accepted,rejected
