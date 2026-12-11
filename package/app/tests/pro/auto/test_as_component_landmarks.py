"""Exercise transfer guards using analytic absorption curves, independently of the holdouts."""
import numpy as np
import pytest

from xasweb.pro.component_evidence import assess_component


def profile(e, center):
    return 1 / (1 + np.exp(np.clip((center - 2.5 - e) / .9, -100, 100))) + .8 * np.exp(-((e-center)/1.8)**2)


def assess(kind, *, gap=False, separation=4.5, domain=('As', 'K'), bias=.23):
    energy = np.arange(11845., 11947., .4)
    first = profile(energy, 11870.)
    second = profile(energy, 11870. + separation)
    data = (first if kind == 'target' else second) + bias
    if kind == 'offset':
        data = profile(energy, 11867.) + bias
    if gap:
        ok = (energy < 11867.) | (energy > 11872.)
        energy, first, second, data = (x[ok] for x in (energy, first, second, data))
    ids = ['target', 'competitor']
    return assess_component(ids[0], ids, 'sample', energy, data,
                            [(energy, first), (energy, second)], 0, True, [], absorption_edge=domain)


@pytest.mark.parametrize(('kind', 'status', 'preference'), [
    ('target', 'supported', 'target_preferred'),
    ('alternative', 'not_supported', 'alternative_preferred')])
def test_landmarks_and_omission_separate_structure_from_fit_quality(kind, status, preference):
    result = assess(kind)
    assert result['status'] == status
    evidence = result['evidence']
    assert evidence['full_rms_within_limit'] is False
    assert evidence['measured_landmarks']['comparison'] == preference
    assert evidence['quantification'] == 'not_established'


@pytest.mark.parametrize('overrides', [
    {'kind': 'target', 'gap': True}, {'kind': 'target', 'separation': 1.0},
    {'kind': 'target', 'domain': ('Zn', 'K')}, {'kind': 'offset'}])
def test_large_residual_cannot_pass_with_unsuitable_or_disagreeing_landmarks(overrides):
    assert assess(**overrides)['status'] == 'inconclusive'
