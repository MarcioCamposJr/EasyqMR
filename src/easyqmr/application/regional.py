"""Regional analysis produces persistent objects rather than transient plot summaries."""

from easyqmr.application.project import ObjectKind, RegionalResult
from easyqmr.core.acquisition import readonly
from easyqmr.core.statistics import region_statistics


def analyze_regions(project, map_ids, segmentation_ids=()):
    if not map_ids:
        raise ValueError("Select at least one quantitative map.")
    if any(project.is_stale(key) for key in segmentation_ids):
        raise ValueError("Replace outdated segmentations before creating a regional analysis.")
    rows, samples = [], []
    for map_id in map_ids:
        node = project.get(map_id, ObjectKind.MAP)
        if project.is_stale(map_id):
            raise ValueError("Recompute outdated maps before creating a new regional analysis.")
        data = node.payload
        if data.unit == "code":
            raise ValueError("A categorical status map is not a quantitative parameter.")
        for region_id in segmentation_ids or [None]:
            region = project.get(region_id, ObjectKind.SEGMENTATION) if region_id else None
            mask = region.payload if region else None
            stats, values = region_statistics(
                data.values,
                data.affine,
                valid=data.valid,
                mask=mask.mask if mask else None,
                mask_affine=mask.affine if mask else None,
            )
            rows.append(
                {
                    "map_id": map_id,
                    "map": node.name,
                    "unit": data.unit,
                    "region_id": region_id,
                    "region": region.name if region else "Full volume",
                    **stats,
                }
            )
            samples.append(readonly(values))
    payload = RegionalResult(
        tuple(rows), tuple(samples), {"std_ddof": 0, "validity": "finite and valid"}
    )
    return project.add_result(
        payload,
        f"ROI statistics {len(project.items(ObjectKind.RESULT)) + 1}",
        (*map_ids, *segmentation_ids),
    )
