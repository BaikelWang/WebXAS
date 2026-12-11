"""Bind independent physical repeat scans to the target without adding a fit endmember."""
from .projects import ProjectError
from .detector_gain import apply_gain_context, gain_comparison, valid_gain_record

ARRAY_RELATIONS = {'same_side_excluding_target', 'same_side_including_target', 'opposite_side'}
HARD = {'repeat_amplitude_mismatch', 'repeat_shape_mismatch', 'edge_conflict'}
SOFT = {'repeat_consistent_array_differs', 'array_reference_review', 'insufficient_evidence', 'gain_setting_changed'}
RAW_EXCLUDED = {'normalized','difference','background','chi_fit_table','r_space','q_space','chi','corrected_chi'}


def control_ids(pair):
    return [pair[key] for key in ('repeat_dataset_id', 'array_dataset_id') if pair.get(key)]


def _problem(target, datasets, pair):
    if not isinstance(pair, dict):
        return '请选择同一物理探测元件的独立复扫。'
    if not all(isinstance(pair.get(field), str) and pair[field].strip()
               for field in ('repeat_dataset_id','detector_id','target_scan_id','repeat_scan_id','note')):
        return '请注明物理元件、两次扫描编号和配对依据。'
    if pair.get('same_state_confirmed') is not True or pair['target_scan_id'].strip()==pair['repeat_scan_id'].strip():
        return '需要同一样品、同一状态、不同采集编号的两次扫描。'
    if not isinstance(pair.get('comparable_units'),bool):
        return '请说明两次扫描的信号单位和增益是否可比。'
    if 'signal_unit' in pair and not isinstance(pair['signal_unit'],str):
        return '信号单位应为文本。'
    if pair['comparable_units'] and not pair.get('signal_unit','').strip():
        return '比较原始阶跃需要注明共同信号单位及可比增益。'
    gain = pair.get('gain_record')
    if gain is not None and not valid_gain_record(gain):
        return '请提供两次有效增益设置、相同设置单位和原始出处。输入已校正时请记录校正依据。'
    aid=pair.get('array_dataset_id')
    if aid is not None and (not isinstance(aid,str) or not aid):
        return '请选择有效的阵列数据。'
    if aid and pair.get('array_relationship') not in ARRAY_RELATIONS:
        return '请注明阵列与该元件的位置关系及是否包含该元件。'
    if not aid and pair.get('array_relationship'):
        return '请同时指定阵列数据及其采集关系。'
    ids=[target.id,*control_ids(pair)]
    if len(ids)!=len(set(ids)) or any(id not in datasets for id in ids):
        return '样品、复扫和可选阵列必须绑定工程内不同的数据记录。'
    for id in ids:
        d=datasets[id]
        if d.kind!='mu' or d.metadata.get('import_processing_state') in RAW_EXCLUDED:
            return '复扫检验需要原始能量域吸收信号。'
        if not target.element or not target.edge or (d.element,d.edge)!=(target.element,target.edge):
            return '请核对三条测量所声明的吸收元素和吸收边。'
        if d.sample_id and target.sample_id and d.sample_id!=target.sample_id:
            return '样品 ID 不一致，请核对测量归属。'
        if any(k in d.conditions and k in target.conditions and d.conditions[k]!=target.conditions[k]
               for k in ('temperature_K','potential_V','state','pressure','pressure_GPa')):
            return '测量条件不一致，不能作为同状态复扫。'
    repeat=datasets[pair['repeat_dataset_id']]
    if target.raw_file.sha256==repeat.raw_file.sha256:
        return '目标与复扫来自相同原始字节；请提供独立采集记录。'
    for d,scan in [(target,pair['target_scan_id']),(repeat,pair['repeat_scan_id'])]:
        if d.metadata.get('detector_id') not in (None,'',pair['detector_id']) or d.metadata.get('acquisition_id') not in (None,'',scan):
            return '数据已保存的探测元件或扫描编号与本次配对声明冲突。'
    if aid:
        a=datasets[aid]
        if a.metadata.get('acquisition_id') not in (None,'',pair['target_scan_id']):
            return '阵列数据与目标元件应来自同一次扫描。'
        if a.raw_file.sha256==repeat.raw_file.sha256 and a.raw_file.sha256!=target.raw_file.sha256:
            return '阵列来自复扫的原始字节，请选择原扫描同次的阵列。'
        if target.raw_file.sha256==a.raw_file.sha256 and target.mapping==a.mapping:
            return '阵列使用了目标元件的同一数据列。'
    return None


def detector_questions(project, intent):
    pairs=intent.conditions.get('detector_repeats',{})
    if pairs=={}: return []
    datasets={d.id:d for d in project.datasets}
    def question(message, did=None):
        return dict(code='detector_declaration', dataset_id=did, dataset_ids=[did] if did else [],
                    message=message, blocking=True, fields=[], preview=None, task_impacts=[intent.task])
    if not isinstance(pairs,dict) or not pairs:
        return [question('请按目标谱声明复扫关系。')]
    if not intent.guided_version or intent.task=='plot' or intent.use_existing_processing or intent.series.get('merge_repeats'):
        return [question('复扫检验需要原始单次采集，请选择分析模式并分别导入各次测量。')]
    result=[]
    for did,pair in pairs.items():
        message=_problem(datasets[did], datasets,pair) if did in datasets and did in intent.dataset_ids else '复扫关系只能绑定到本次选中的目标谱。'
        if message:result.append(question(message,did if did in datasets else None))
    return result


def detector_limit(intent, record):
    from .auto_contracts import effective_operations
    if not record or intent.task=='plot': return None
    status=record['status']
    if status in HARD:
        return 'detector_repeat_unstable',record['summary']
    if status in SOFT or not record.get('comparable_units'):
        if intent.task in ('exafs','series') or effective_operations(intent):
            return 'detector_repeat_scope', '该复扫记录尚未建立可用于定量或跨谱比较的强度尺度。请核对通道、量纲和独立测量。'
    return None


def add_detector_assessment(findings, store, project, target, intent):
    report = assess_detector(store, project, target, intent)
    if report is None:
        return findings
    if not any(item['scope']=='near_edge' for item in findings):
        findings = [*findings, dict(dataset_id=target.id, scope='near_edge', status='inconclusive',
                                   summary='原始近边证据不足。', action='查看原始采集', evidence={})]
    for item in findings:
        item['evidence']['detector_repeat'] = report
        status=report['status']
        if status in HARD:
            item.update(status='inconclusive' if item['scope']=='near_edge' else 'unavailable',
                        summary=report['summary'], action='查看同元件复扫的检查记录')
        elif (status in SOFT or not report.get('comparable_units')) and item['scope']=='near_edge' and item['status']=='usable':
            item.update(status='limited', summary=report['summary'], action='查看同元件复扫的检查记录')
    return findings


def assess_detector(store, project, target, intent):
    from .auto_processing import _edge_prior, _raw, inspect_input, resolve_input_mapping
    from .detector_repeat import compare_detector_repeats
    pair=intent.conditions.get('detector_repeats',{}).get(target.id)
    if not pair: return None
    datasets={d.id:d for d in project.datasets}
    def curve(d,scan,detector):
        resolved=d.model_copy(deep=True)
        resolved.mapping=resolve_input_mapping(_raw(store,project.id,d),d)[0]
        x,y=inspect_input(store,project.id,resolved,allow_missing=True)
        try:
            e0,_,_= _edge_prior(resolved,x,y,{}, {})
        except ProjectError:
            e0=None
        return dict(dataset_id=d.id, source_sha256=d.raw_file.sha256, energy_eV=x, signal=y,
                    e0_eV=e0, acquisition_id=scan.strip(), detector_id=detector,
                    signal_unit=pair.get('signal_unit','').strip() if detector==pair['detector_id'] else '')
    a=pair.get('array_dataset_id')
    gain = gain_comparison(pair)
    comparable = gain['amplitude_comparable'] if gain else pair['comparable_units']
    try:
        report=compare_detector_repeats(curve(target,pair['target_scan_id'],pair['detector_id']),
                  curve(datasets[pair['repeat_dataset_id']],pair['repeat_scan_id'],pair['detector_id']),
                  comparable_units=comparable,
                  array_control=curve(datasets[a],pair['target_scan_id'],'array') if a else None,
                  array_relationship=pair.get('array_relationship'))
    except (ValueError, RuntimeError) as exc:
        report=dict(method='detector-repeat',status='insufficient_evidence',
                    summary='复扫输入未能完成相同坐标上的比较。请核对原始列和能区。',
                    reasons=[str(exc)], scope='not_verified')
    if report['status']=='repeat_consistent_array_differs':
        # Both residuals share an array from the first acquisition. Their
        # correlation does not establish that the array is independently stable.
        report['array_comparison']['reference_acquisitions'] = 1
        report['array_comparison']['independent_confirmation'] = False
        report['status'] = 'array_reference_review'
        report['summary'] = '同一元件的两次复扫相符。与单次阵列有谱形差异，可查看对照，需用独立阵列或不同拟合窗复核。'
    apply_gain_context(report, gain)
    report.update(binding=dict(pair),comparable_units=comparable,energy_basis='native_eV_no_added_shift',
                  input_sources={i:datasets[i].raw_file.sha256 for i in [target.id,*control_ids(pair)]})
    return report
