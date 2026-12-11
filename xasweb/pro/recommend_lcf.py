"""Candidate references and numerical screening on a common near-edge interval."""
from itertools import combinations

import numpy as np
from fastapi import HTTPException
from xraydb import xray_edge

from .. import xas_library as library
from ..import_formats import describe
from ..ingest import InputError
from .auto_processing import _raw, inspect_input, resolve_input_mapping
from .preprocessing import load_array
from .projects import ProjectError

EXPLICIT_PHASE = {'hematite_explicit', 'polymorph_explicit', 'metal_label'}


def project_curve(store, project, dataset, existing=False, ordinate='norm'):
    if existing:
        from .workflows import _existing_processing
        p = _existing_processing(store, project, dataset)
        if p.metadata.get('external_plot_only') or not {'energy', ordinate} <= p.arrays.keys():
            raise ProjectError('lcf_snapshot', '该快照没有可用于 LCF 的同定义归一化谱。', dataset.id)
        return tuple(load_array(store, project.id, p.arrays[key]) for key in ('energy', ordinate))
    d = dataset.model_copy(deep=True)
    raw = _raw(store, project.id, d)
    state = d.metadata.get('import_processing_state') or describe(raw, d.filename, d.kind).get('processing_state','unknown')
    if state not in ('unknown','mu','corrected_mu') or (state=='corrected_mu' and not d.metadata.get('external_processing_note')):
        raise ProjectError('reference_input', '需要明确来源的原始或已校正 μ(E)，外部派生谱不能重复归一化。', d.id)
    d.mapping, _, _ = resolve_input_mapping(raw, d)
    return inspect_input(store, project.id, d)


def public_source(row):
    # Explicit source phase designations, documented provenance and product rights.
    return (library.eligible_reference(row) and bool(row.get('source_url')) and
            bool(row.get('curve_sha256')) and (row.get('source_reviewed') is True or
            row.get('phase_status') in EXPLICIT_PHASE))


def row_source(row):
    return {**library.curve_summary(row), 'curve_sha256': row['curve_sha256'],
            'temperature': row.get('temperature'), 'phase_status': row.get('phase_status')}


def ref_key(row):
    return 'library:' + str(row['id'])


def local_references(project, intent):
    declared = set(intent.reference_ids)
    starter = project.metadata.get('demo_starter', {}).get('recipe', {}).get('intent', {})
    declared.update(starter.get('reference_ids', []))
    for d in project.datasets:
        if d.metadata.get('guided_reference') or d.metadata.get('import_role') in ('reference', 'standard_reference'):
            declared.add(d.id)
    return [d for d in project.datasets if d.id in declared and d.id not in intent.dataset_ids]


def inspect_references(store, project, intent):
    data = {d.id: d for d in project.datasets}
    samples = [data[id_] for id_ in intent.dataset_ids]
    identities = {(d.element, d.edge) for d in samples}
    if len(identities) != 1 or any(d.kind != 'mu' or not d.element or not d.edge for d in samples):
        raise ProjectError('reference_identity', '候选筛选需要样品已声明同一吸收元素、边及 μ(E) 输入。')
    element, edge = next(iter(identities))
    nominal = xray_edge(element, edge)
    if nominal is None:
        raise ProjectError('reference_identity', '数据库缺少该元素及吸收边的筛选基准。')
    if intent.conditions.get('reference_calibration') or intent.calibration_ids:
        raise ProjectError('reference_calibrated_range', '附加校准改变能轴，请依据校准后的处理快照设置参考和拟合窗。')
    existing = intent.use_existing_processing
    ordinate = intent.lcf.get('normalization_ordinate', 'norm')
    originals = {d.raw_file.sha256 for d in samples}
    curves = [project_curve(store, project, d, existing, ordinate) for d in samples]
    normalized = [library.normalize(*curve, nominal.energy) for curve in curves]
    identities = {library.spectrum_identity(y) for y in normalized}
    ranked, rejected, entries = [], [], {}
    refs = local_references(project, intent)
    def candidate(key, label, source, x, y, raw_hash, owned, required):
        if raw_hash in originals:
            raise ProjectError('reference_self', '与样品共享原始谱。')
        trace = library.normalize(x, y, nominal.energy)
        fingerprint = library.spectrum_identity(trace)
        if fingerprint in identities:
            raise ProjectError('reference_duplicate', '与样品或其他参考为同一谱形。')
        identities.add(fingerprint)
        rmse = float(np.mean([np.sqrt(np.mean((t - trace)**2)) for t in normalized]))
        entry = {'key':key, 'label':label, 'source':source, 'rmse':rmse, 'owned':owned,
                 'selected':required, 'sha256':raw_hash}
        ranked.append(entry)
        entries[key] = (x, y)
    for d in refs:
        if (d.element, d.edge) != (element, edge) or d.kind != 'mu':
            rejected.append({'key':d.id, 'reason':'元素、边或谱类型不同。'})
            continue
        try:
            x, y = project_curve(store, project, d, existing, ordinate)
            source = {'project_dataset_id':d.id, 'filename':d.filename, 'conditions':d.conditions,
                      'mapping':d.mapping.model_dump(mode='json'), **(d.metadata.get('knowledge_source') or {})}
            candidate('project:'+d.id, d.metadata.get('display_name') or d.filename, source, x, y,
                      d.raw_file.sha256, True, d.id in intent.reference_ids)
        except (ValueError, RuntimeError) as exc:
            rejected.append({'key':d.id, 'reason':str(exc)})
    if not existing and (not refs or all(d.metadata.get('guided_reference') for d in refs)):
        for row in library.published_records().values():
            if (row.get('element'), row.get('edge')) != (element, edge) or not public_source(row):
                continue
            try:
                _, _, x, y = library.reference_curve(row)
                candidate(ref_key(row), row.get('label') or row['id'], row_source(row), x, y,
                          row['curve_sha256'], False, False)
            except (InputError, ProjectError, HTTPException, UnicodeError, ValueError) as exc:
                rejected.append({'key':row['id'], 'reason':str(exc)})
    ranked.sort(key=lambda r:(not r['selected'], r['rmse'], r['key']))
    ranked = ranked[:max(12, len(intent.reference_ids))]
    return ranked, rejected, curves, entries, nominal.energy


def window_and_correlation(samples, references, nominal, requested=None):
    spectra = samples + list(references.values())
    lo = max([nominal-20.] + [float(x[0]) for x, _ in spectra])
    hi = min([nominal+80.] + [float(x[-1]) for x, _ in spectra])
    if requested is None:
        if any(not x[0] <= nominal <= x[-1] for x,_ in spectra):
            raise ProjectError('reference_coverage', '自动近边窗要求所有谱实测覆盖吸收边。')
        for x,_ in spectra:
            for idx in np.flatnonzero(np.diff(x)>5):
                left,right = x[idx:idx+2]
                if left < nominal < right:
                    raise ProjectError('reference_gap','吸收边处存在超过 5 eV 的采样缺口。')
                if right<=nominal:
                    lo=max(lo,float(right))
                if left>=nominal:
                    hi=min(hi,float(left))
    if requested is not None:
        bounds = np.asarray(requested, dtype=float)
        if bounds.shape != (2,) or not np.isfinite(bounds).all():
            raise ProjectError('lcf_window', '共同拟合窗须为两个有限的绝对能量。')
        lo, hi = map(float, bounds)
    if hi <= lo or any(lo<x[0] or hi>x[-1] or np.count_nonzero((x>=lo)&(x<=hi))<15 for x,_ in spectra):
        raise ProjectError('reference_coverage', '样品及参考谱缺少完整公共能窗或实测点不足。')
    for x,_ in spectra:
        if np.any((x[:-1]<hi) & (x[1:]>lo) & (np.diff(x)>5)):
            raise ProjectError('reference_gap','所选能窗跨过超过 5 eV 的未实测区间。')
    grid = samples[0][0]
    grid = grid[(grid>=lo)&(grid<=hi)]
    # Screening uses measured ordinates on the first sample's grid. Final fit
    # uses processed normalized ordinates and its own SVD/sensitivity diagnostics.
    pairs = []
    for (ka,(xa,ya)), (kb,(xb,yb)) in combinations(references.items(), 2):
        a, b = np.interp(grid,xa,ya), np.interp(grid,xb,yb)
        rho = float(np.corrcoef(a,b)[0,1]) if np.ptp(a)>0 and np.ptp(b)>0 else None
        if rho is None or not np.isfinite(rho) or abs(rho)>=.98:
            pairs.append({'keys':[ka,kb], 'r':rho if rho is not None and np.isfinite(rho) else None})
    return [lo,hi], pairs
