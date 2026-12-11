"""Scoped parameter previews and the actual values used by the engine."""
from .auto_processing import resolve_settings
from .projects import ProjectError

# key, label, unit, automatic origin, Larch operation, keyword
SPEC = {
    'e0': ('归一化边位 E₀', 'eV', '目标边附近的实测导数', 'pre_edge', 'e0'),
    'pre1': ('前边起点', 'eV', '相对 E₀ 的覆盖窗口', 'pre_edge', 'pre1'),
    'pre2': ('前边终点', 'eV', '相对 E₀ 的覆盖窗口', 'pre_edge', 'pre2'),
    'norm1': ('后边起点', 'eV', '相对 E₀ 的覆盖窗口', 'pre_edge', 'norm1'),
    'norm2': ('后边终点', 'eV', '相对 E₀ 的覆盖窗口', 'pre_edge', 'norm2'),
    'nnorm': ('归一化阶数', '', '有效后边窗宽', 'pre_edge', 'nnorm'),
    'rbkg': ('背景截止 R', 'Å', '经验起点及邻近值检验', 'autobk', 'rbkg'),
    'bkg_kweight': ('背景 k 权重', '', '处理配方', 'autobk', 'kweight'),
    'kmin': ('傅里叶 k 起点', 'Å⁻¹', '实测覆盖与窗边界', 'xftf', 'kmin'),
    'kmax': ('傅里叶 k 终点', 'Å⁻¹', '实测覆盖与窗边界', 'xftf', 'kmax'),
    'kweight': ('变换 k 权重', '', '处理配方', 'xftf', 'kweight'),
    'dk': ('窗过渡宽度', 'Å⁻¹', '处理配方', 'xftf', 'dk'),
}

def parameter_rows(params, kind, normalization_only, overrides, snapshot=None):
    calls = {} if snapshot is None else {c['operation']: c['arguments'] for c in snapshot.resolved_calls}
    if 'pre_edge_line' in calls:
        calls['pre_edge']=calls['pre_edge_line']
    rows = []
    for key, (label, unit, origin, operation, argument) in SPEC.items():
        if snapshot is not None:
            if argument not in calls.get(operation, {}):
                continue
            value = calls[operation][argument]
        else:
            if (operation != 'xftf' and kind == 'chi') or (normalization_only and operation != 'pre_edge'):
                continue
            value = getattr(params, key)
        rows.append(dict(key=key, label=label, unit=unit, value=value, source='手动指定' if key in overrides else origin))
    return rows


def previews(store, project, intent, inspected):
    if intent.task == 'plot':
        return [], []
    models = {}
    if intent.model_id or intent.model_recipe_id:
        from .auto_models import resolve_model
        try:
            model, _ = resolve_model(project, intent)
            models = {b.dataset_id:b for b in model.bindings}
        except (ValueError, RuntimeError):
            pass
    rows, errors = [], []
    for did in dict.fromkeys(intent.dataset_ids + intent.reference_ids):
        record = inspected[did]
        d = record['dataset']
        group = dict(dataset_id=did, filename=d.filename, kind=d.kind, fields=[], note='')
        group['overview'] = record.get('overview', [])
        rows.append(group)
        if record['error']:
            group['note'] = '确认通道后显示自动设置。'
            continue
        if did in models:
            binding=models[did]
            group['model_transform']=binding.transform.model_dump(mode='json')
            group['note']='沿用已确认模型；可调整本次拟合窗口。'
            continue
        if intent.use_existing_processing:
            from .workflows import _existing_processing
            try:
                pp=_existing_processing(store,project,d)
                group['recorded'] = parameter_rows(pp.parameters,d.kind,pp.metadata.get('normalization_only',False),{},pp)
                group['note']='沿用处理记录 '+pp.id
            except ProjectError as exc:
                group['note']=str(exc)
            continue
        if intent.task == 'exafs' or record['state'] in ('normalized','difference','background','chi_fit_table','r_space','q_space'):
            group['note']='确认适用输入或模型后显示实际设置。'
            continue
        if d.kind=='chi' and set(intent.dataset_overrides.get(did,{}))-{'kmin','kmax','kweight','dk'}:
            message='χ(k) 输入仅支持变换窗口与权重。'
            errors.append((did,'chi_overrides',message));group['note']=message
            continue
        if intent.conditions.get('reference_calibration') or intent.series.get('merge_repeats'):
            group['note']='完成参考校准或重复扫描合并后记录最终数值。'
            if intent.dataset_overrides.get(did):
                group['note'] += ' 已保存逐谱设置。'
            continue
        try:
            # The automatic baseline is still shown when an invalid manual draft is entered.
            default_intent = intent.model_copy(update={'processing_overrides':{}, 'dataset_overrides':{}})
            manual = bool(intent.processing_overrides or intent.dataset_overrides.get(did))
            try:
                automatic, _, _, ev0, short0, _ = resolve_settings(store, project, d, default_intent)
            except ProjectError as exc:
                if exc.code!='normalization_unresolved':
                    raise
                # Preserve the attempted settings so a failed automatic default
                # cannot prevent inspection or validation of an explicit choice.
                detail = exc.details
                values = dict(detail['default_fit'], e0=detail['e0_eV'])
                group['fields'] = [dict(key=k,label=spec[0],unit=spec[1],value=values[k],source=spec[2])
                                   for k,spec in SPEC.items() if k in values]
                ev0 = {}; group['normalization_check'] = detail
                if not manual:
                    raise
            else:
                group['fields'] = parameter_rows(automatic,d.kind,short0,{})
            shift=ev0.get('calibration_shift_eV',0)
            if d.kind == 'mu' and shift:
                group['overview'] = [[x+shift,y] for x,y in group['overview']]
            group['coverage'] = ev0.get('measured_energy_range_eV') or ev0.get('measured_k_range') or record['range']
            if ev0.get('short_scan_normalization'):
                group['note']='本谱后边范围较短，仅生成 XANES。'
            defaults = {item['key']:item['value'] for item in group['fields']}
            chosen_evidence = ev0
            overrides = {}
            if manual:
                chosen, _, _, chosen_evidence, short, overrides = resolve_settings(store, project, d, intent)
                group['fields'] = parameter_rows(chosen,d.kind,short,overrides)
            check = chosen_evidence.get('normalization_check')
            if check:
                if check['status']=='descriptive_only':
                    group['fields']=[f for f in group['fields'] if f['key'] in ('e0','pre1','pre2')]
                group['normalization_check'] = check
                group['note'] = check['summary']
            else:
                group.pop('normalization_check',None)
            for field in group['fields']:
                field['automatic'] = defaults.get(field['key'])
                if check and field['key'] in ('norm1','norm2','nnorm') and field['key'] not in overrides:
                    field['source']='实测局部正阶跃与窗口扰动检验'
        except (RuntimeError, ValueError) as exc:
            if getattr(exc,'code',None) in ('normalization_unresolved','normalization_exafs_unsupported'):
                detail = exc.details
                group['normalization_check'] = detail
                actual = detail.get('selected_fit') or detail.get('default_fit',{})
                for field in group['fields']:
                    key = field['key']
                    if key in detail.get('manual_fields',[]) and key in actual:
                        field['automatic'] = field['value']
                        field['value'] = actual[key]
                        field['source'] = '手动指定'
            group['note'] = str(exc)[:450]
            for field in group['fields']:
                field.setdefault('automatic',field['value'])
            errors.append((did,getattr(exc,'code','parameter_value'),group['note']))
    return rows, errors
