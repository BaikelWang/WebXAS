"""Record an instrument setting separately from a measured fluorescence amplitude."""
import math


def valid_gain_record(record):
    if not isinstance(record, dict) or record.get('stage') not in ('detector', 'incident_monitor'):
        return False
    for field in ('original', 'repeat'):
        value = record.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 1e100 or not math.isfinite(value):
            return False
    return (all(isinstance(record.get(field), str) and record[field].strip() for field in ('unit', 'source'))
            and isinstance(record.get('already_corrected'), bool)
            and (not record['already_corrected']
                 or (isinstance(record.get('correction'), str) and bool(record['correction'].strip()))))


def gain_comparison(pair):
    """Return the declared setting comparison without deriving a gain conversion."""
    record = pair.get('gain_record')
    if record is None:
        return None
    changed = record['original'] != record['repeat']
    return {**record, 'changed': changed,
            'amplitude_comparable': pair['comparable_units'] and (not changed or record['already_corrected'])}


def apply_gain_context(report, gain):
    if not gain:
        return
    report['gain_record'] = gain
    if not gain['changed'] or gain['already_corrected']:
        return
    chain = '入射监测 I₀' if gain['stage'] == 'incident_monitor' else '所选探测元件'
    summary = (f'{chain}的两次增益设置不同，原信号幅度不可直接比较。'
               '近边谱形可单独核对，定量前请提供有依据的增益校正记录。')
    report['measurement_status'] = report['status']
    report['gain_summary'] = summary
    if report['status'] not in ('edge_conflict', 'repeat_shape_mismatch', 'repeat_amplitude_mismatch'):
        report.update(status='gain_setting_changed', summary=summary, scope='shape_only')
    report['reasons'].append('uncorrected_gain_setting_change')
