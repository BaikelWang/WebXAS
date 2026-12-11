"""Cross-scan geometry checks require an explicitly identified comparable observation."""


def geometry_questions(project, intent):
    controls = intent.conditions.get('geometry_controls', {})
    if controls == {}:
        return []
    questions = []
    datasets = {d.id:d for d in project.datasets}

    def add(text, did=None):
        questions.append(dict(code='geometry_control', dataset_id=did, dataset_ids=[did] if did else [],
                              message=text, blocking=True, fields=[], preview=None, task_impacts=[intent.task]))

    if not isinstance(controls, dict):
        add('请按样品指定测量几何对照。')
        return questions
    if not intent.guided_version or intent.use_existing_processing or intent.series.get('merge_repeats'):
        add('几何对照需要原始单次测量。请分别载入原谱，并关闭重复扫描合并或快照复用。')
        return questions

    for did, pair in controls.items():
        if did not in intent.dataset_ids or did not in datasets:
            add('几何对照只能绑定到本次分析的样品。')
            continue
        if not isinstance(pair, dict) or not isinstance(pair.get('reference_dataset_id'), str):
            add('请选择与该样品配对的对照谱。', did)
            continue
        rid=pair['reference_dataset_id']
        reference=datasets.get(rid)
        sample=datasets[did]
        relationship=pair.get('relationship')
        if reference is None or did==rid:
            add('请选择项目内另一条实测谱作为对照。', did)
        elif sample.kind!='mu' or reference.kind!='mu':
            add('几何对照需要两条能量域吸收谱。', did)
        elif not sample.element or not sample.edge or (sample.element,sample.edge)!=(reference.element,reference.edge):
            add('请在数据条件中确认样品和对照的元素与吸收边相同。', did)
        elif relationship not in ('same_material_matched_state','simultaneous_channel'):
            add('请注明同材料同状态的独立测量，或同次采集的另一探测通道。', did)
        elif not isinstance(pair.get('note'),str) or not pair['note'].strip():
            add('请填一句配对依据，例如同批材料在相同温度下分别测了毛细管和压片。', did)
        elif sample.raw_file.sha256==reference.raw_file.sha256 and (
                relationship!='simultaneous_channel' or sample.mapping==reference.mapping):
            add('这两条记录来自相同原始字节。请提供独立测量，或明确选择不同的实测通道。', did)
        elif any(k in sample.conditions and k in reference.conditions and
                 sample.conditions[k]!=reference.conditions[k] for k in ('temperature_K','potential_V')):
            add('谱中声明的温度或电位不一致，请使用相同状态的对照。', did)
    return questions
