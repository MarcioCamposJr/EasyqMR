"""User-facing quality information; technical provenance stays in the export."""


def quality_text(analysis) -> str:
    report = analysis.report
    summary = report["summary"]
    counts = summary["status_counts"]
    parameter = report.get("estimated_parameter", "T2")
    names = {
        "valid": "Valid fits",
        "excluded": "Outside mask or below threshold",
        "invalid_signal": "Missing, nonpositive or nonfinite signal",
        "non_decaying": "Non-decaying signal",
        "fit_failed": "Failed fits",
        "at_bound": f"Fits at a {parameter} bound",
    }
    lines = ["QUALITY CONTROL", "", f"Volume voxels: {summary['voxel_count']:,}"]
    lines.extend(f"{text}: {counts[name]:,}" for name, text in names.items())
    lines.extend(
        [
            "",
            "MODEL AND PARAMETERS",
            report.get("equation", "S(TE) = S₀ × exp(−TE / T2)"),
            "TE (ms): " + ", ".join(f"{value:g}" for value in report["echo_times_ms"]),
            f"{parameter} bounds: {report['options']['min_t2_ms']:g} "
            f"to {report['options']['max_t2_ms']:g} ms",
            f"First-echo signal threshold: {report['options']['signal_threshold']:g}",
            f"Solver: {report['method']}",
            "",
            "INTERPRETATION",
            "A valid fit converged within the configured bounds.",
            "Review curves and residuals: a high R² does not establish accuracy.",
            "Invalid map values are NaN; the status map records the reason.",
            "This model does not correct noise floor, motion or stimulated echoes.",
            "",
            "EXPORT",
            f"{parameter} (ms), S₀, R², RMSE, status and a provenance report.",
            "The report records software versions, parameters, geometry and data hashes.",
            "",
            "Research use. Clinical validation has not been performed.",
        ]
    )
    return "\n".join(lines)
