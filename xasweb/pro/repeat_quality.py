"""Gross mismatch check for declared replicates, performed before averaging."""
import numpy as np
from .projects import ProjectError


def compare_repeats(energies, signals, merged):
    grid=merged['energy']
    curves=[np.interp(grid,x,y) for x,y in zip(energies,signals)]
    width=max(4,min(len(grid)//6,30))
    spans=[]; normalized=[]
    for y in curves:
        origin=float(np.median(y[:width]))
        span=float(np.percentile(y,90)-origin)
        if not np.isfinite(span) or span<=np.finfo(float).eps:
            raise ProjectError('repeat_shape','重复扫描缺少可比较的正吸收跃迁，保留逐谱结果。')
        spans.append(span);normalized.append((y-origin)/span)
    worst=0.
    for i,y in enumerate(normalized):
        for ref in normalized[:i]:
            worst=max(worst,float(np.sqrt(np.mean((y-ref)**2))))
    ratio=max(spans)/min(spans)
    # These are gross engineering flags on the common native scale, not an
    # estimate of noise, a fit cutoff, or evidence of scientific equivalence.
    if worst>.20 or ratio>2.0:
        raise ProjectError('repeat_shape',f'共同能区归一化 RMS 差 {worst:.3f}，跃迁幅度比 {ratio:.2f}；请核对测次，已保留逐谱结果。')
    return dict(common_grid_points=len(grid), max_pair_normalized_rms=worst, step_ratio=ratio,
                rms_review_limit=.20, step_ratio_review_limit=2.0, energy_realigned_to_sample=False)
