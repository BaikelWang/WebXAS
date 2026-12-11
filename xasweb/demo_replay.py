"""Replay frozen demonstrations through native workflows and compare scientific deliveries."""
from __future__ import annotations

import hashlib
import io
import json
from contextlib import ExitStack
from zipfile import ZipFile

import numpy as np
from fastapi import APIRouter
from pydantic import Field

from .pro.api import ProfessionalRoute
from .pro.contracts import AssetRef, Contract
from .pro.delivery import MAX_DELIVERY_BYTES, delivery_manifest
from .pro.projects import ProjectError, ProjectStore

router = APIRouter(prefix='/api/demos', tags=['demo-replay'], route_class=ProfessionalRoute)
RTOL = 1e-7
ATOL = 1e-9


class CompareRequest(Contract):
    project_id: str = Field(min_length=1, max_length=100)
    workflow_id: str = Field(min_length=1, max_length=100)
    delivery_id: str = Field(min_length=1, max_length=100)


class Package:
    def __init__(self, stack, payload):
        self.manifest = delivery_manifest(payload)
        if self.manifest is None:
            raise ProjectError('demo_delivery', '交付缺少版本化科学图件清单。')
        self.zip = stack.enter_context(ZipFile(io.BytesIO(payload)))
        self.workflow = self.json('project/workflow.json')
        self.runs = self.json('project/fit-runs.json')
        self.processing = self.json('project/processing-snapshots.json')
        self.pp = {p['id']: p['dataset_id'] for p in self.processing}
        self.fit = {r['id']: tuple(b['dataset_id'] for b in r['input_snapshot']['model']['bindings'])
                    for r in self.runs}

    def blob(self, name):
        entry = self.manifest['files'].get(name)
        if entry is None or not 0 <= entry['byte_size'] <= MAX_DELIVERY_BYTES:
            raise ProjectError('demo_delivery', '科学文件缺失或超出交付限制。', name)
        if self.zip.getinfo(name).file_size != entry['byte_size']:
            raise ProjectError('demo_delivery', '科学文件长度与清单不符。', name)
        data = self.zip.read(name)
        if hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise ProjectError('demo_delivery', '科学文件哈希与清单不符。', name)
        return data

    def json(self, name):
        return json.loads(self.blob(name))

    def input_lineage(self):
        with ZipFile(io.BytesIO(self.blob('project/project.webxas.zip'))) as embedded:
            if embedded.getinfo('project.json').file_size > MAX_DELIVERY_BYTES:
                raise ProjectError('demo_delivery', '图件内工程声明超出限制。')
            project = json.loads(embedded.read('project.json'))
        ids = set(self.workflow['intent']['dataset_ids'] + self.workflow['intent'].get('reference_ids', []))
        fields = ('id','element','edge','kind','conditions','mapping','sample_id','raw_file','arrays','mask',
                  'correction_states','reference_dataset_id')
        datasets = {d['id']: {k:d.get(k) for k in fields} for d in project['datasets'] if d['id'] in ids}
        if set(datasets) != ids:
            raise ProjectError('demo_inputs', '交付缺少工作流使用的样品或参考谱。')
        return datasets

    def sources(self, root):
        # Normalize generated analysis IDs to their actual sample/fit bindings; preserve source order.
        refs = []
        def visit(node):
            if isinstance(node, list):
                for item in node:
                    visit(item)
            elif isinstance(node, dict):
                for key, val in sorted(node.items()):
                    if key in ('dataset_id','reference_id','reference_ids','state_key','raw_sha256','path_id'):
                        refs.append([key, val])
                    elif key in ('processing_revision_id','processing_id') and val:
                        refs.append(['processing_dataset', self.pp[val]])
                    elif key in ('processing_ids','processing_revision_ids') and val:
                        refs.append(['processing_datasets', [self.pp[i] for i in val]])
                    elif key == 'run_id' and val:
                        refs.append(['fit_datasets', self.fit[val]])
                    elif key not in ('arrays','series_arrays','feature_arrays','lcf_arrays'):
                        visit(val)
        visit(root)
        return refs


class Comparison:
    def __init__(self):
        self.figures = self.arrays = self.variables = self.mismatch_count = 0
        self.mismatches = []
        self.additional_annotations = []
        self.max_abs_difference = 0.0

    def fail(self, location, reason, **details):
        self.mismatch_count += 1
        if len(self.mismatches) < 60:
            self.mismatches.append(dict(location=location, reason=reason, **details))

    def exact(self, location, left, right):
        if left != right:
            self.fail(location, '项目、设置或来源不一致')

    def number(self, location, left, right):
        left, right = np.asarray(left), np.asarray(right)
        if left.shape != right.shape or left.dtype.kind != right.dtype.kind:
            self.fail(location, '形状或数据类型不一致', baseline_shape=list(left.shape), actual_shape=list(right.shape))
            return
        if left.dtype.kind not in 'fciub':
            if not np.array_equal(left, right):
                self.fail(location, '类别或掩码不一致')
            return
        finite = np.isfinite(left) & np.isfinite(right)
        maximum = float(np.max(np.abs(right[finite].astype(complex) - left[finite].astype(complex)))) if finite.any() else 0.
        self.max_abs_difference = max(self.max_abs_difference, maximum)
        if left.dtype.kind in 'iub':
            good = right == left
        else:
            good = np.isclose(right, left, rtol=RTOL, atol=ATOL, equal_nan=True) & ~np.isinf(left) & ~np.isinf(right)
        if not np.all(good):
            self.fail(location, '数值超过容差或缺失位置不一致', mismatched_values=int(np.count_nonzero(~good)), max_abs_difference=maximum)

    def values(self, location, left, right):
        if isinstance(left, dict) and isinstance(right, dict):
            self.exact(location + '/字段', set(left), set(right))
            for key in sorted(left.keys() & right.keys()):
                self.values(location + '/' + str(key), left[key], right[key])
        elif isinstance(left, list) and isinstance(right, list):
            self.exact(location + '/数量', len(left), len(right))
            for i, (a,b) in enumerate(zip(left, right)):
                self.values(f'{location}/{i}', a,b)
        elif type(left) in (float, int) and type(right) in (float, int):
            self.variables += 1
            self.number(location, float(left), float(right))
        else:
            self.exact(location, left, right)

    def result(self):
        return {'passed': self.mismatch_count == 0 and self.arrays > 0 and self.figures > 0,
                'figures': self.figures, 'arrays': self.arrays, 'variables': self.variables,
                'rtol': RTOL, 'atol': ATOL, 'mismatch_count': self.mismatch_count, 'mismatches': self.mismatches,
                'max_abs_difference': self.max_abs_difference, 'additional_annotations':self.additional_annotations,
                'scope': '比较同一冻结处理谱、分析条件与软件下的科学输出。物理准确度见各案例的外部参照。'}


def _scientific_values(value):
    """Strip generated file references, retain quantities, scientific names, masks and settings."""
    if isinstance(value, list):
        return [_scientific_values(x) for x in value]
    if isinstance(value, dict):
        if {'sha256','path','byte_size'} <= set(value):
            return {'stored_array': True}
        skip = {'processing_id','processing_ids','processing_revision_id','processing_revision_ids','run_id',
                'snapshot_sha256','arrays','fit_run_ids'}
        return {k:_scientific_values(v) for k,v in value.items() if k not in skip}
    return value


def _panels(package):
    rows = package.manifest['figures']
    result = {f['panel_id']:f for f in rows}
    if len(result) != len(rows) or not result:
        raise ProjectError('demo_figures', '图件清单为空或面板重复。')
    return result


def compare_deliveries(baseline, actual):
    checks = Comparison()
    with ExitStack() as stack:
        old, new = Package(stack, baseline), Package(stack, actual)
        for key in ('presentation','figure_families','style'):
            checks.exact(key, old.manifest[key], new.manifest[key])
        checks.exact('工作流状态', (old.workflow['state'], new.workflow['state']), ('succeeded','succeeded'))
        checks.exact('工作流意图', old.workflow['intent'], new.workflow['intent'])
        checks.exact('原始输入与状态声明', old.input_lineage(), new.input_lineage())
        for pack in (old,new):
            pair = pack.manifest.get('difference_pair') or []
            pack.pair = [pack.pp[pid] for pid in pair]
        checks.exact('差谱操作数与次序', old.pair, new.pair)
        for key in ('features','lcf_results','series'):
            checks.values(key, _scientific_values(old.workflow.get(key)), _scientific_values(new.workflow.get(key)))
        def inputs(pkg):
            return {p['dataset_id']: {k:p.get(k) for k in ('arrays','mask','parameters','calibration_id','noise','resolved_calls')}
                    for p in pkg.processing}
        checks.exact('处理谱与参数', inputs(old), inputs(new))
        def step_states(pkg):
            return [(s['stage'],s.get('dataset_id'),s['state']) for s in pkg.workflow['steps']]
        checks.exact('步骤状态与覆盖', step_states(old), step_states(new))
        checks.exact('交付缺项', _scientific_values(old.manifest.get('missing',[])), _scientific_values(new.manifest.get('missing',[])))
        left, right = _panels(old), _panels(new)
        checks.exact('图件集合', set(left), set(right))
        for key in sorted(left.keys() & right.keys()):
            checks.figures += 1
            a,b = left[key],right[key]
            for label in ('family','dataset_ids','sample_names'):
                checks.exact(key+'/'+label,a.get(label),b.get(label))
            checks.exact(key+'/来源', old.sources(a['sources']), new.sources(b['sources']))
            spec_a, spec_b = old.json(a['spec_file']), new.json(b['spec_file'])
            # A renderer may add presentation hints (e.g. distinct_curves). Compare the scientific axes and assignments.
            def coordinates(spec):
                fields = ('x','y','z','ys','xlabel','ylabel','colorlabel','labels','ticks','data_keys',
                          'valid_masks','state_valid','error_keys','error_valid_masks','state_labels','elements')
                return [{k:panel[k] for k in fields if k in panel} for panel in spec['panels']]
            checks.exact(key+'/坐标与图例',coordinates(spec_a),coordinates(spec_b))
            def metrics(spec):
                return [{k:metric.get(k) for k in ('label','unit','value')}
                        for metric in spec.get('insight',{}).get('metrics',[])]
            checks.values(key+'/图中指标', metrics(spec_a), metrics(spec_b))
            method_a = _scientific_values(spec_a.get('method',{}))
            method_b = _scientific_values(spec_b.get('method',{}))
            # A newer renderer may annotate quantities that were absent from the frozen figure.
            # Check every baseline field, retaining unmatched additional annotations in the response.
            for field in sorted(method_b.keys() - method_a.keys()):
                checks.additional_annotations.append(key+'/'+field)
            checks.values(key+'/方法与科学数值',method_a,{k:v for k,v in method_b.items() if k in method_a})
            def npz(pkg, fig):
                files = [f for f in fig['data_files'] if f.endswith('.npz')]
                if len(files) != 1:
                    raise ProjectError('demo_arrays','每张图需有且仅有一份可核验的科学数组。',key)
                return np.load(io.BytesIO(pkg.blob(files[0])), allow_pickle=False)
            with npz(old,a) as aa, npz(new,b) as bb:
                checks.exact(key+'/数组集合',set(aa.files),set(bb.files))
                if not aa.files:
                    checks.fail(key, '图件没有科学数组')
                for name in sorted(set(aa.files) & set(bb.files)):
                    checks.arrays += 1
                    checks.number(key+'/'+name, aa[name],bb[name])
        def fitted(pkg):
            return {pkg.fit[r['id']]: r for r in pkg.runs}
        af, bf = fitted(old), fitted(new)
        if len(af) != len(old.runs) or len(bf) != len(new.runs):
            checks.fail('拟合','存在无法唯一对应的拟合绑定')
        checks.exact('拟合样品集合',set(af),set(bf))
        for binding in af.keys() & bf.keys():
            a,b = af[binding],bf[binding]
            key = '拟合/' + '+'.join(binding)
            checks.exact(key+'/状态',a['task_state'],b['task_state'])
            for field in ('converged','uncertainty_basis','parameters','statistics'):
                checks.values(key+'/'+field,a['result'].get(field),b['result'].get(field))
        return checks.result()


def _case(demo_id, project_id):
    from .demo_api import checked_asset, get_record
    record = get_record(demo_id)
    store = ProjectStore()
    project = store.read(project_id)
    mark = project.metadata.get('demo_template') or {}
    if mark.get('id') != demo_id or mark.get('archive_sha256') != record['archive_sha256']:
        raise ProjectError('demo_ancestry', '当前工程与指定演示模板不匹配。', project_id)
    return record, store, project, checked_asset(record, 'delivery')


@router.get('/{demo_id}/replay-plan')
def replay_plan(demo_id: str, project_id: str):
    record, _, project, baseline = _case(demo_id, project_id)
    with ExitStack() as stack:
        package = Package(stack,baseline)
        w,m = package.workflow,package.manifest
        if w['id'] != record['workflow_id'] or m['workflow_id'] != w['id']:
            raise ProjectError('demo_workflow','演示基准工作流与目录不匹配。')
        return {'expected_revision':project.revision, 'workflow_id':w['id'], 'delivery_id':record['delivery_id'],
                'intent':w['intent'],'style':m['style'],'presentation':m['presentation'],
                'figure_families':m['figure_families'],
                'difference_datasets':[package.pp[x] for x in m.get('difference_pair') or []]}


@router.post('/{demo_id}/compare')
def compare_demo(demo_id: str, request: CompareRequest):
    record, store, project, baseline = _case(demo_id, request.project_id)
    workflow = next((w for w in project.metadata.get('automation_runs',[]) if w['id'] == request.workflow_id),None)
    candidate = next((d for d in project.metadata.get('automation_deliveries',[]) if d['id'] == request.delivery_id),None)
    if not workflow or not candidate or candidate['workflow_id'] != workflow['id'] or workflow['id'] == record['workflow_id']:
        raise ProjectError('demo_workflow','需要当前演示工程中新计算的工作流及对应图件包。')
    actual = store.read_asset(project.id, AssetRef.model_validate(candidate['asset']))
    m = delivery_manifest(actual)
    if not m or m['project_id'] != project.id or m['workflow_id'] != workflow['id']:
        raise ProjectError('demo_workflow','新交付包的工程或工作流归属不一致。')
    return compare_deliveries(baseline,actual)
