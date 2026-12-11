"""Predict measurements of an independently identified room-temperature Cu foil from standard foils."""
import numpy as np

def room_temperature_prediction(base, facility, bank, family):
    """No measured target or target outcome is accepted. Exclude the entire target facility."""
    data=bank['facilities']
    available=sorted(name for name in data if name!=facility)
    if len(available)<3:
        raise ValueError('At least three independent source facilities are required.')
    if family not in ('s1','staged'):
        raise ValueError('Only the registered simple and staged fcc templates are supported.')
    residuals=np.array([data[n]['mean_residual'][family] for n in available])
    normalizers=np.array([data[n]['single_mse'] for n in available])
    # Minimize relative held-out MSE, one vote per facility; weight is bounded to a convex correction.
    numerator=denominator=0.
    for i,residual in enumerate(residuals):
        other=np.delete(residuals,i,axis=0).mean(axis=0)
        numerator+=np.mean(other*residual)/normalizers[i]
        denominator+=np.mean(other**2)/normalizers[i]
    weight=float(np.clip(numerator/denominator,0,1))
    base=np.asarray(base,dtype=float)
    if base.shape!=residuals.shape[1:] or not np.isfinite(base).all():
        raise ValueError('The forecast must use exactly the registered finite grid.')
    corrected=base+weight*residuals.mean(axis=0)
    return dict(predicted_k2chi=corrected.tolist(),mean_correction=(corrected-base).tolist(),
                development_weight=weight,donor_facilities=available,
                donor_residual_sample_sd=residuals.std(axis=0,ddof=1).tolist(),
                donor_residual_mean_sem=(residuals.std(axis=0,ddof=1)/np.sqrt(len(available))).tolist(),
                empirical_reference_use='donor high-k observed residuals from training facilities only',
                scientific_scope='conditional spectral prediction for preidentified near-room-temperature metallic fcc copper')
