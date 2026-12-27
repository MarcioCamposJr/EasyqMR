# EasyqMR

EasyqMR is a research workstation from Inbrain Lab for quantitative MRI.
Use the desktop to review DICOM acquisitions, align images, edit masks and compare parametric maps. Use the command line for repeatable T2 mapping. For research use only.

## Batch T2 mapping

With Python 3.11 or newer and uv, run from the cloned repository. This example assumes a four-volume NIfTI with echo times of 10, 20, 30 and 40 ms in volume order.

```sh
uv run --no-default-groups easyqmr-map echoes.nii.gz results/run-01 --echo-times-ms 10 20 30 40
```

For one classic MR DICOM series, use the directory as input and omit the echo times.

```sh
uv run --no-default-groups easyqmr-map data/series results/run-02
```

Choose a new output directory for each run. Inspect `status.nii.gz` alongside the T2, S0, R² and RMSE maps. Keep `report.json` with the maps for provenance. Use synthetic data when reporting issues.

## Getting Started

Follow these steps to get started with EasyqMR:

1. Clone this repository:
   ```bash
   git clone https://github.com/MarcioCamposJr/EasyqMR.git
   cd EasyqMR
   ```

2. Launch EasyqMR with uv. The first run installs the desktop dependencies and Brainchop, plus
   TotalSegmentator on x64 Windows, x64 or ARM64 Linux, and Apple Silicon with macOS 14 or newer.
   ```bash
   uv run easyqmr
   ```

In **Preparation tools → Segmentation → TotalSegmentator**, select an MRI observation and click
**Estimate**. Select a detected structure to review it in the viewer, then click **Save segment** to
add an editable mask to the project. The tool uses the [TotalSegmentator MRI model](https://github.com/wasserth/TotalSegmentator#usage)
in fast mode (3 mm). The first estimate downloads the model weights for local inference.

On x64 Windows and Linux with a compatible NVIDIA driver, launch with CUDA support:

```bash
uv run --no-group cpu --group cuda easyqmr
```

In the TotalSegmentator **Compute** field, **Automatic** uses CUDA when available and otherwise
uses the CPU. Brainchop's **Automatic** setting uses its bundled runtime and can use CUDA with
the standard launch command.
