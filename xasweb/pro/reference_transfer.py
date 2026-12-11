"""Conditional binary reference adequacy under an independently specified error budget."""
import math

import numpy as np

from .projects import ProjectError


def library_projection_only(result):
    """Retain the scientific scope on derived products, including earlier transfer records."""
    return ((result.get('interpretation_scope') or {}).get('quantity') == 'library_projection_only'
            or (result.get('reference_transfer') or {}).get('status') == 'outside_transfer_bound')


def binary_reference_envelope(energy, matrix, data, *, rms_bound, evidence):
    """Solve the feasible simplex interval for a trapezoidal energy RMS bound.

    This deterministic envelope is an applicability and sensitivity diagnostic.
    Its validity follows the supplied spectral bound and the assumed endmembers,
    and the interval has no probabilistic confidence level.
    """
    if (isinstance(rms_bound, bool) or not isinstance(rms_bound, (int, float))
            or not math.isfinite(rms_bound) or rms_bound <= 0
            or not isinstance(evidence, str) or not evidence.strip()):
        raise ProjectError("reference_transfer_budget", "Supply a positive finite RMS budget and documented reference-transfer evidence.")
    energy, matrix, data = np.asarray(energy), np.asarray(matrix), np.asarray(data)
    if (energy.ndim != 1 or len(energy) < 3 or matrix.shape != (len(energy),2) or data.shape != energy.shape
            or not all(np.isfinite(v).all() for v in (energy, matrix, data))):
        raise ProjectError("reference_transfer_arrays", "The diagnostic needs two finite reference arrays on the same energy grid as the sample.")
    increments = np.diff(energy)
    if (increments <= 0).any():
        raise ProjectError("reference_transfer_arrays", "The energy grid must be strictly increasing.")
    weights = np.r_[increments[0], increments[:-1] + increments[1:], increments[-1]] / (2 * (energy[-1] - energy[0]))
    d = (matrix[:,0] - matrix[:,1]) * np.sqrt(weights)
    z = (data - matrix[:,1]) * np.sqrt(weights)
    direction = float(np.linalg.norm(d))
    low = high = None
    if direction == 0:
        best = None
        minimum = float(np.linalg.norm(z))
        if minimum <= rms_bound:
            low, high = 0., 1.
    else:
        unit = d / direction
        component = float(z @ unit)
        best = float(np.clip(component/direction, 0., 1.))
        minimum = float(np.linalg.norm(z-best*d))
        if minimum <= rms_bound:
            orthogonal = float(np.linalg.norm(z-component*unit))
            # Express the squared difference as a product to avoid cancellation
            # for a bound close to the norm of the orthogonal residual.
            radius = math.sqrt(max(0., (rms_bound-orthogonal)*(rms_bound+orthogonal)))
            low = float(np.clip((component-radius)/direction, 0., 1.))
            high = float(np.clip((component+radius)/direction, 0., 1.))
    return {
        "status": "outside_transfer_bound" if low is None else "compatible_with_transfer_bound",
        "first_component_fraction_range": None if low is None else [low, high],
        "second_component_fraction_range": None if low is None else [1-high, 1-low],
        "best_energy_rms_fraction": best, "min_energy_integrated_rms": minimum,
        "rms_bound": float(rms_bound), "bound_evidence": evidence.strip(),
        "weighting": "trapezoidal in energy", "interpretation": "conditional sensitivity interval under the declared error budget",
        "probability_coverage": None,
    }
