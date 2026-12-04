"""Batch processing entry point with the same use case as the desktop."""

import argparse
import sys
from pathlib import Path

from easyqmr.application.analysis import analyze
from easyqmr.core.t2 import FitOptions
from easyqmr.io.dicom import load_dicom
from easyqmr.io.export import export_analysis
from easyqmr.io.nifti import load_nifti
from easyqmr.io.series import load_mask


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="EasyqMR research T2 mapping (not diagnostic).")
    parser.add_argument(
        "input", type=Path, help="4D NIfTI or directory with one classic MR DICOM series"
    )
    parser.add_argument("output", type=Path, help="New directory for maps and report")
    parser.add_argument(
        "--echo-times-ms", type=float, nargs="+", help="NIfTI echo times in volume order"
    )
    parser.add_argument("--mask", type=Path, help="Binary NIfTI mask matching source geometry")
    parser.add_argument("--min-t2-ms", type=float, default=0.1)
    parser.add_argument("--max-t2-ms", type=float, default=5000)
    parser.add_argument("--signal-threshold", type=float, default=0)
    args = parser.parse_args(argv)
    try:
        if args.output.exists():
            raise FileExistsError("Output directory already exists; choose a new directory.")
        if args.input.is_dir():
            if args.echo_times_ms is not None:
                raise ValueError("DICOM echo times come from metadata; overrides are not accepted.")
            series = load_dicom(args.input)
        else:
            series = load_nifti(args.input, args.echo_times_ms)
        mask = load_mask(args.mask, series) if args.mask else None
        options = FitOptions(args.min_t2_ms, args.max_t2_ms, args.signal_threshold)
        analysis = analyze(series, mask=mask, options=options)
        destination = export_analysis(analysis, args.output)
    except (ValueError, OSError, RuntimeError) as error:
        print(f"EasyqMR: {error}", file=sys.stderr)
        return 2
    print(f"Exported research results to {destination}")
    print(f"Valid voxels: {analysis.report['summary']['status_counts']['valid']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
