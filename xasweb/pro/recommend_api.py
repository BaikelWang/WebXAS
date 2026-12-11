"""Project-scoped candidate inspection and explicit, revision-checked confirmation."""
from datetime import datetime, timezone
from hashlib import sha256

from fastapi import APIRouter
from pydantic import Field, StrictBool

from .. import xas_library as library
from .api import ProfessionalRoute
from .auto_api import PreflightRequest, checked_project
from .auto_contracts import normalize_intent
from .auto_preflight import _inspect
from .contracts import Contract, Dataset
from .projects import ProjectError, canonical
from .recommend_lcf import inspect_references, public_source, row_source, window_and_correlation
from .recommend_models import models

router = APIRouter(prefix='/api/auto', tags=['guided-analysis'], route_class=ProfessionalRoute)
KEY = 'guided_confirmations_v1'


class Inspect(PreflightRequest):
    role_reference_ids: list[str] = Field(default_factory=list, max_length=8)
    review_again: bool = False


class Confirm(Inspect):
    keys: list[str] = Field(min_length=1,max_length=8)
    note: str = Field(min_length=1,max_length=1500)
    sum_to_one: StrictBool = False
    confirmed: StrictBool
    fingerprints: dict[str,str] = Field(min_length=1,max_length=8)


def digest(value):
    return sha256(canonical(value)).hexdigest()


def analysis(project, request):
    i = normalize_intent(request.intent)
    if i.task not in ('process','xanes','exafs'):
        raise ProjectError('recommendation_task','此模式请使用对应的专业设置。')
    if not set(i.dataset_ids+i.reference_ids+request.role_reference_ids) <= {d.id for d in project.datasets}:
        raise ProjectError('dataset_scope','候选适用的数据必须属于当前工程。')
    if i.task=='xanes' and request.role_reference_ids:
        if set(i.dataset_ids)&set(request.role_reference_ids):
            raise ProjectError('reference_self','参考谱不能同时是本次样品。')
        i.reference_ids = list(dict.fromkeys(request.role_reference_ids))
    return i


def scope(project, i, refs, model_id, *, portable=True):
    ids = set(i.dataset_ids+refs)
    ds = [d.model_dump(mode='json',exclude={'raw_text'}) for d in project.datasets if d.id in ids]
    model = next((m for m in project.models if m.id==model_id),None)
    pids = {p.path_id for b in model.bindings for p in b.paths} if model else set()
    processes = {p.id:p for p in project.processing}
    pp = [processes.get(b.processing_revision_id) for b in model.bindings] if model else []
    if i.use_existing_processing and not model:
        latest = {p.dataset_id:p for p in project.processing if not p.metadata.get('automation_sensitivity')}
        for did, active_id in project.metadata.get('active_processing_ids', {}).items():
            chosen=processes.get(active_id)
            if chosen and chosen.dataset_id==did and not chosen.metadata.get('automation_sensitivity'):
                latest[did]=chosen
        pp = [latest.get(did) for did in sorted(ids)]
    conditions = {k:v for k,v in i.conditions.items() if k not in {
        'reference_applicability_confirmed','reference_applicability_note',
        'joint_applicability_confirmed','joint_applicability_note'}}
    namespace = {'format':'guided-confirmation-inputs-v2'} if portable else {'project_id':project.id}
    return digest({**namespace,'samples':sorted(i.dataset_ids),'datasets':ds,
        'model':model.model_dump(mode='json') if model else None,
        'paths':[p.model_dump(mode='json') for p in project.paths if p.id in pids],
        'processing':[p.model_dump(mode='json') if p else None for p in pp],
        'calibrations':[c.model_dump(mode='json') for c in project.calibrations
                        if c.id in i.calibration_ids.values() or model and c.kind=='s02'],
        'conditions':conditions,'series':i.series,'overrides':i.processing_overrides,'dataset_overrides':i.dataset_overrides,'fit':i.fit,
        'calibration_ids':i.calibration_ids,'use_existing_processing':i.use_existing_processing})


def saved(project, i):
    for r in reversed(project.metadata.get(KEY, [])):
        if r['task']!=i.task or set(r['samples'])!=set(i.dataset_ids):
            continue
        patch = r['patch']
        refs, mid = patch.get('reference_ids',[]),patch.get('model_id')
        if (i.reference_ids and set(i.reference_ids)!=set(refs)) or (i.model_id and mid!=i.model_id):
            continue
        if any(i.conditions.get(k) and i.conditions[k]!=v for k,v in patch.get('conditions',{}).items() if k.endswith('_note')):
            continue
        if i.model_recipe_id or any(patch.get('lcf',{}).get(k)!=v for k,v in i.lcf.items()):
            continue
        if scope(project,i,refs,mid,portable=r.get('version',1)>=2)==r['scope']:
            return r
    return None


def repeat_groups(store, project, i):
    by_id = {d.id:d for d in project.datasets}
    buckets, skipped = {}, []
    for did in i.dataset_ids:
        d = by_id[did]
        row = _inspect(store,project,d)
        if (row['error'] or not d.sample_id or not d.element or not d.edge or d.kind!='mu' or
            row['state'] not in ('mu','unknown') or d.lineage and not d.metadata.get('mapping_source_dataset_id') or
            d.metadata.get('import_role')=='merged'):
            skipped.append(did)
            continue
        key = digest([d.sample_id,d.element,d.edge,d.conditions,row['dataset'].mapping.model_dump(),d.correction_states])
        buckets.setdefault(key,[]).append(d)
    return [{'sample_id':ds[0].sample_id,'conditions':ds[0].conditions,'ids':[d.id for d in ds],
             'labels':[d.filename for d in ds],
             'duplicate':len({d.raw_file.sha256 for d in ds})!=len(ds)}
            for ds in buckets.values() if len(ds)>1], skipped


def inspect(store, project, request):
    i = analysis(project,request)
    if i.task=='process':
        groups, skipped = repeat_groups(store,project,i)
        return {'task':i.task,'groups':groups,'skipped':skipped}
    r = saved(project,i)
    if r and not request.review_again:
        return {'task':i.task,'saved':r}
    if i.task=='exafs':
        candidates, rejected = models(store,project,i)
        return {'task':i.task,'candidates':[with_fingerprint(row) for row in candidates],'rejected':rejected}
    if i.requested_operations is not None and 'lcf' not in i.requested_operations and not request.review_again:
        return {'task':i.task,'configured':True}
    if i.lcf.get('preset') or (i.conditions.get('reference_applicability_confirmed') and not request.review_again):
        return {'task':i.task,'configured':True}
    candidates,rejected,samples,curves,nominal = inspect_references(store,project,i)
    keys = [r['key'] for r in candidates if r['selected']]
    window,pairs = window_and_correlation(samples,{key:curves[key] for key in keys},nominal,i.lcf.get('window_eV'))
    # Preview possible pairwise instability before the user chooses their subset.
    from itertools import combinations
    pair_checks = []
    for a,b in combinations(candidates, 2):
        try:
            _,warnings=window_and_correlation(samples,{k:curves[k] for k in (a['key'],b['key'])},nominal,i.lcf.get('window_eV'))
            pair_checks.extend(warnings)
        except ProjectError:
            continue
    return {'task':i.task,'candidates':[with_fingerprint(row) for row in candidates],
            'rejected':rejected,'window_eV':window,'pair_checks':pair_checks,
            'correlated_pairs':pairs,'screening_window_eV':[nominal-4,nominal+50]}


def with_fingerprint(row):
    return {**row,'fingerprint':digest(row)}


def verify_shown(req,rows):
    if req.fingerprints!={r['key']:digest(r) for r in rows}:
        raise ProjectError('recommendation_changed','候选的来源或数值依据已变化，请刷新重新核对。')


def import_reference(store,project,candidate):
    rid = candidate['key'].split(':',1)[1]
    if candidate['owned']:
        return rid
    row = library.published_records().get(rid)
    if (not row or not public_source(row) or row_source(row)!=candidate['source']):
        raise ProjectError('reference_source_changed','该谱库记录或来源权限已变化，请刷新。')
    path,blob,_,_ = library.reference_curve(row)
    digest_id = row['curve_sha256']
    did = 'ref_'+digest_id[:32]
    existing = next((d for d in project.datasets if d.id==did),None)
    if existing:
        if existing.raw_file.sha256!=digest_id or existing.metadata.get('knowledge_source')!=row_source(row):
            raise ProjectError('reference_source_changed','同名工程记录与来源不一致。')
        return did
    d = Dataset(id=did,filename=path.name,raw_file=store.put_asset(project.id,blob,path.name),
        raw_text=blob.decode('utf-8-sig'),element=row['element'],edge=row['edge'],
        metadata={'mapping_confirmed':True,'data_kind':'experimental','guided_reference':True,
                  'display_name':candidate['label'],'knowledge_source':row_source(row)})
    project.datasets.append(d)
    return did


def confirm(store, project, req):
    if not req.confirmed or not req.note.strip() or len(set(req.keys))!=len(req.keys):
        raise ProjectError('confirmation_required','请选择不同候选，记录物理依据并确认。')
    i = analysis(project,req)
    patch, evidence = {}, {}
    if i.task=='xanes':
        if i.lcf.get('preset'):
            raise ProjectError('lcf_preset_conflict','已有专用配方，请在该配方中调整。')
        available,_,samples,curves,nominal = inspect_references(store,project,i)
        selected = {r['key']:r for r in available}
        if any(k not in selected for k in req.keys):
            raise ProjectError('reference_scope','所选参考不属于当前可用候选。')
        verify_shown(req,[selected[k] for k in req.keys])
        if i.lcf.get('nonnegative',True) is not True or i.lcf.get('energy_shifts',False):
            raise ProjectError('lcf_constraints','此配方要求非负系数及固定能轴。')
        bounds,corr = window_and_correlation(samples,{key:curves[key] for key in req.keys},nominal,i.lcf.get('window_eV'))
        refs = [import_reference(store,project,selected[k]) for k in req.keys]
        patch = {'reference_ids':refs,'lcf':{**i.lcf,'window_eV':bounds,'nonnegative':True,
                 'sum_to_one':req.sum_to_one,'normalization_ordinate':i.lcf.get('normalization_ordinate','norm')},
                 'conditions':{'reference_applicability_confirmed':True,'reference_applicability_note':req.note.strip()}}
        evidence = {'selected':[selected[k] for k in req.keys],'window_eV':bounds,
                    'correlated_pairs':corr,'closure_basis':'user_confirmed_complete' if req.sum_to_one else 'open'}
    elif i.task=='exafs':
        candidates,_ = models(store,project,i)
        chosen = next((r for r in candidates if req.keys==[r['key']]),None)
        if chosen is None:
            raise ProjectError('model_required','请选择满足当前数据、噪声及信息量校验的工程模型。')
        verify_shown(req,[chosen])
        patch = {'model_id':chosen['key'],'conditions':{}}
        if len(chosen['bindings'])>1:
            patch['conditions'] = {'joint_applicability_confirmed':True,'joint_applicability_note':req.note.strip()}
        evidence = chosen
    else:
        raise ProjectError('recommendation_task','重复扫描和标准校准应使用测量声明。')
    record = {'version':2,'task':i.task,'samples':i.dataset_ids,'patch':patch,'note':req.note.strip(),
        'at':datetime.now(timezone.utc).isoformat(),'evidence':evidence,
        'scope':scope(project,i,patch.get('reference_ids',[]),patch.get('model_id'))}
    project.metadata[KEY] = [*project.metadata.get(KEY,[]),record]
    result = store.save(project,req.expected_revision)
    return {'project_id':project.id,'revision':result.revision,'saved':record}


@router.post('/projects/{project_id}/recommendations')
def get_recommendations(project_id:str,req:Inspect):
    store,project = checked_project(project_id,req.expected_revision)
    return inspect(store,project,req)


@router.post('/projects/{project_id}/recommendations/confirm')
def confirm_recommendations(project_id:str,req:Confirm):
    store,project = checked_project(project_id,req.expected_revision)
    return confirm(store,project,req)
