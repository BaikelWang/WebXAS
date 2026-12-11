"""Capture input-axis declarations separately from shifts applied by WebXAS."""
from math import isfinite


def recorded_axes(project, source_hashes, input_revision):
    records = {}
    for dataset in project.datasets:
        if dataset.id not in source_hashes:
            continue
        declaration = dataset.metadata.get('energy_axis_record')
        if not isinstance(declaration, dict) or declaration.get('basis') not in (
                'as_recorded', 'author_calibrated', 'simultaneous_reference'):
            continue
        record = {'basis': declaration['basis'], 'dataset_id': dataset.id,
                  'raw_sha256': source_hashes[dataset.id], 'input_revision': input_revision,
                  'filename': dataset.filename}
        for key in ('scale', 'scale_id', 'reference_material', 'source', 'note'):
            value = declaration.get(key)
            if isinstance(value, str) and value.strip():
                record[key] = value.strip()
        for key in ('anchor_eV', 'applied_shift_eV'):
            value = declaration.get(key)
            if type(value) in (int, float) and isfinite(value):
                record[key] = value
        records[dataset.id] = record
    return records


def compare_component_axes(datasets, processing):
    """Check the declared energy frame before interpreting As K edge landmarks."""
    keys = []
    for dataset in datasets:
        axis = dataset.metadata.get('energy_axis_record')
        if (not isinstance(axis, dict) or axis.get('basis') not in ('as_recorded','simultaneous_reference','author_calibrated')
                or not _text(axis, 'source') or not _text(axis, 'reference_material')):
            return 'undocumented'
        scale = axis.get('scale')
        frame = _text(axis, 'scale_id')
        if scale == 'relative' and frame:
            keys.append(('relative', frame, _text(axis, 'reference_material').casefold()))
        elif scale == 'absolute':
            anchor = axis.get('anchor_eV')
            if type(anchor) not in (int, float) or not isfinite(anchor) or anchor <= 0:
                return 'undocumented'
            # A shared protocol or source plus the same reference feature.
            keys.append(('absolute', frame or _text(axis, 'source'), _text(axis, 'reference_material').casefold(), anchor))
        else:
            return 'undocumented'
    if len(set(keys)) != 1:
        return 'no_common_frame'
    offsets = {(item.parameters.energy_shift, item.calibration_id) for item in processing}
    if len(offsets) != 1:
        return 'different_processing_shifts'
    return 'common_' + keys[0][0]


def _text(axis, name):
    value = axis.get(name)
    return value.strip() if isinstance(value, str) else ''
