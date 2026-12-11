"""Conditional support for a selected measured reference. No concentration calibration."""
import numpy as np

from .projects import ProjectError
from .xanes import solve_coefficients


_AS_WINDOW = (11860., 11883.)
_FEATURE_NAMES = ('white_line_eV', 'rise_2eV_secant_eV', 'rise_4eV_secant_eV')


def _as_landmarks(energy, signal):
    """Read three energy landmarks from resolved As K-edge data on the recorded energy scale."""
    low, high = _AS_WINDOW
    # Bracket the analysis grid and both difference stencils with measured points.
    left = np.searchsorted(energy, low - 2., side='right') - 1
    right = np.searchsorted(energy, high + 2., side='left')
    if left < 0 or right >= len(energy):
        return {'status': 'insufficient_coverage'}
    gap = float(np.diff(energy[left:right+1]).max())
    if gap > 1.05:
        return {'status': 'insufficient_sampling', 'max_native_gap_eV': gap}
    grid = np.arange(low, high + 0.125, 0.25)
    mu = np.interp(grid, energy, signal)
    peak = float(grid[np.argmax(mu)])
    positions = [peak]
    for width in (1., 2.):
        secant = np.interp(grid + width, energy, signal) - np.interp(grid - width, energy, signal)
        positions.append(float(grid[np.argmax(secant)]))
    result = dict(zip(_FEATURE_NAMES, positions))
    result['max_native_gap_eV'] = gap
    if (not low + 4 <= peak <= high - 4 or any(p in (low, high) for p in positions)
            or any(rise >= peak for rise in positions[1:])):
        return {**result, 'status': 'unresolved_extremum'}
    contrast = mu.max() - max(np.interp([peak-4., peak+4.], energy, signal))
    result['minimum_flank_contrast'] = float(contrast)
    return {**result, 'status': 'resolved' if contrast >= .10 else 'unresolved_peak'}


def _compare_as_landmarks(energy, data, refs, ids, index):
    observed = _as_landmarks(energy, data)
    standards = [_as_landmarks(rx, ry) for rx, ry in refs]
    result = {'window_eV': list(_AS_WINDOW), 'sample': observed, 'references': dict(zip(ids, standards)),
              'max_native_gap_eV': 1.05, 'max_match_distance_eV': 1.5, 'min_separation_eV': 3.,
              'calibration_perturbation_eV': [-1., 1.], 'interpolation_grid_step_eV': .25,
              'calibration_basis': 'recorded energy axes; relative sensitivity tested, no independently verified absolute registration',
              'method_reference': 'https://doi.org/10.1021/es049358b',
              'comparison': 'unresolved'}
    if any(s['status'] != 'resolved' for s in [observed, *standards]):
        return result
    x = np.array([observed[k] for k in _FEATURE_NAMES])
    a, b = [np.array([s[k] for k in _FEATURE_NAMES]) for s in standards]
    result['reference_separations_eV'] = np.abs(a - b).tolist()
    if np.any(np.abs(a - b) < 3.):
        return result
    for j, (candidate, other) in enumerate(((a, b), (b, a))):
        distances = np.abs(x - candidate)
        if np.any(distances > 1.5):
            continue
        if all(np.all(np.abs(x - candidate + drift) < np.abs(x - other + drift)) for drift in (-1., 0., 1.)):
            result.update(comparison='target_preferred' if j == index else 'alternative_preferred',
                          preferred_reference_id=ids[j], distances_eV=distances.tolist())
            break
    return result


def assess_component(target, ids, sample_id, energy, data, refs, index, sum_to_one, constraints,
                     *, absorption_edge=None):
    if target not in ids:
        raise ProjectError('lcf_target', '要核实的组分必须是本次选用的参考谱。', sample_id)
    keep = [j for j in range(len(ids)) if j != index]
    evidence = {'policy': 'target-omission-v3', 'target_reference_id': target, 'reference_ids': ids,
                'min_coefficient': .10, 'min_relative_rms_gain': .25, 'min_absolute_rms_gain': .015,
                'max_full_rms': .15, 'sensitivity': [], 'structure_support': 'insufficient',
                'quantification': 'not_established', 'mass_fraction': 'not_estimated'}

    def report(status, summary, preference='insufficient'):
        evidence['structure_support'] = preference
        return {'dataset_id': sample_id, 'scope': 'component', 'status': status, 'summary': summary,
                'evidence': evidence, 'action': '查看拟合曲线、残差与参考谱'}

    if not keep or constraints:
        evidence['limitations'] = constraints or ['no_competing_reference']
        return report('inconclusive', '参考条件或拟合目标不足以检验该组分。')
    for shrink, shift in ((0, 0), (5, 0), (10, 0), (0, -.5), (0, .5)):
        low = max(energy[0] + shrink, max(x[0] + shift for x, y in refs))
        high = min(energy[-1] - shrink, min(x[-1] + shift for x, y in refs))
        valid = (energy >= low) & (energy <= high)
        if valid.sum() < max(15, len(ids) + 3):
            continue
        x, y = energy[valid], data[valid]
        design = np.column_stack([np.interp(x - shift, rx, ry) for rx, ry in refs])
        full = solve_coefficients(design, y, sum_to_one)
        reduced = solve_coefficients(design[:, keep], y, sum_to_one)
        rms = float(np.sqrt(np.mean((y - design @ full) ** 2)))
        omitted = float(np.sqrt(np.mean((y - design[:, keep] @ reduced) ** 2)))
        delta = omitted - rms
        result = {'window_eV': [float(x[0]), float(x[-1])], 'relative_reference_shift_eV': shift,
                  'coefficient': float(full[index]), 'rms_full': rms, 'rms_without_target': omitted,
                  'rms_gain': delta, 'relative_gain': float(delta / max(omitted, 1.e-12))}
        evidence['sensitivity'].append(result)
        if (shrink, shift) == (0, 0):
            evidence.update(result)
    trials = evidence['sensitivity']
    if len(trials) != 5:
        return report('inconclusive', '共同能区不足以检验窗口和能标敏感性。')
    votes = [t['coefficient'] >= .10 and t['relative_gain'] >= .25 and t['rms_gain'] >= .015 for t in trials]
    good_fit = all(t['rms_full'] <= .15 for t in trials)
    evidence['full_rms_within_limit'] = good_fit
    evidence['relative_preference'] = all(votes)
    comparison = 'unresolved'
    if absorption_edge == ('As', 'K') and len(ids) == 2 and sum_to_one:
        landmarks = _compare_as_landmarks(energy, data, refs, ids, index)
        evidence['measured_landmarks'] = landmarks
        comparison = landmarks['comparison']
    if all(votes) and comparison == 'target_preferred':
        message = '白线、主上升沿和移除参比检验均偏向目标参比，支持相应局部环境。'
        if not good_fit:
            message += '整体拟合仍有偏差，结论限于当前参比和能标。'
        return report('supported', message, comparison)
    if not any(votes) and comparison == 'alternative_preferred':
        return report('not_supported', '白线和主上升沿更接近另一参比，加入目标参比的证据不足。', comparison)
    if 'measured_landmarks' in evidence:
        return report('inconclusive', '移除参比检验与实测白线、上升沿尚未共同支持同一结论。请核对能标和参比适用性。')
    if good_fit and all(votes) and comparison != 'alternative_preferred':
        return report('supported', '加入目标参比后，当前参考组合在各拟合窗的误差均减小。', 'target_preferred')
    if good_fit and not any(votes) and comparison != 'target_preferred':
        return report('not_supported', '当前实测谱未提供足够证据支持该目标组分。')
    if not good_fit:
        return report('inconclusive', '参考组合整体偏差较大，近边特征与移除目标参比的检验尚不足以确认。')
    return report('inconclusive', '近边特征、能标或拟合窗检验未给出一致判断。')
