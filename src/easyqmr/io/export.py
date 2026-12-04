"""Export an atomic research result directory, preserving the input affine."""

import json
import shutil
import tempfile
from pathlib import Path

import nibabel as nib
import numpy as np

from easyqmr.application.analysis import Analysis, sha256_file


def export_analysis(analysis: Analysis, destination: str | Path) -> Path:
    """Create a new directory; refuse to overwrite an existing result."""
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(
            "Choose a new result directory; existing results are never overwritten."
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".easyqmr-", dir=destination.parent))
    try:
        result = analysis.result
        fields = {
            (
                "t2star_ms" if analysis.report.get("model_id") == "mono_t2star" else "t2_ms"
            ): result.t2_ms,
            "s0": result.s0,
            "r2": result.r_squared,
            "rmse": result.rmse,
            "status": result.status,
        }
        files = {}
        for name, data in fields.items():
            dtype = np.uint8 if name == "status" else np.float32
            image = nib.Nifti1Image(data.astype(dtype), analysis.affine)
            image.header.set_xyzt_units("mm")
            # sform is authoritative, including shear; qform cannot encode shear exactly.
            image.set_sform(analysis.affine, code=1)
            image.set_qform(None, code=0)
            image.header["descrip"] = b"EasyqMR research output"
            path = staging / f"{name}.nii.gz"
            nib.save(image, path)
            files[path.name] = sha256_file(path)
        report = {**analysis.report, "output_sha256": files}
        (staging / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        # Rename on the same filesystem publishes all files together.
        staging.rename(destination)
    except BaseException:
        shutil.rmtree(staging)
        raise
    return destination
