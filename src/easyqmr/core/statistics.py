"""Descriptive regional statistics with explicit geometry and validity checks."""

import numpy as np

from easyqmr.core.acquisition import same_geometry, validate_affine


def region_statistics(values, affine, *, valid=None, mask=None, mask_affine=None):
    values = np.asarray(values)
    validate_affine(affine)
    if values.ndim != 3:
        raise ValueError("Regional analysis requires a three-dimensional scalar map.")
    if mask is None:
        mask = np.ones(values.shape, dtype=bool)
    else:
        mask = np.asarray(mask)
        if (
            mask_affine is None
            or mask.dtype != np.bool_
            or not same_geometry(values.shape, affine, mask.shape, mask_affine)
        ):
            raise ValueError("ROI shape and physical geometry must match the map.")
    usable = np.isfinite(values)
    if valid is not None:
        if valid.shape != values.shape or valid.dtype != np.bool_:
            raise ValueError("Validity mask must be boolean and match the map.")
        usable &= valid
    samples = values[mask & usable].astype(float)
    count = len(samples)
    voxel_volume = float(abs(np.linalg.det(np.asarray(affine)[:3, :3])))
    stats = {
        "selected_voxels": int(np.count_nonzero(mask)),
        "valid_voxels": count,
        "excluded_voxels": int(np.count_nonzero(mask)) - count,
        "region_volume_mm3": float(np.count_nonzero(mask) * voxel_volume),
        "valid_volume_mm3": count * voxel_volume,
        "std_ddof": 0,
    }
    for key in (
        "mean",
        "median",
        "std",
        "variance",
        "min",
        "max",
        "p05",
        "p25",
        "p75",
        "p95",
        "iqr",
        "coefficient_of_variation",
    ):
        stats[key] = None
    if count:
        mean, std = float(np.mean(samples)), float(np.std(samples))
        p05, p25, p75, p95 = np.percentile(samples, [5, 25, 75, 95])
        stats.update(
            mean=mean,
            median=float(np.median(samples)),
            std=std,
            variance=std**2,
            min=float(np.min(samples)),
            max=float(np.max(samples)),
            p05=float(p05),
            p25=float(p25),
            p75=float(p75),
            p95=float(p95),
            iqr=float(p75 - p25),
            coefficient_of_variation=std / mean if mean > 0 else None,
        )
    return stats, samples
