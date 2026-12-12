# EasyqMR

![Version](https://img.shields.io/badge/Version-0.1-blue.svg)
![License](https://img.shields.io/badge/License-MIT-green.svg)

**Open-source computational tool for formulating parametric maps in quantitative magnetic resonance imaging (MRI) techniques.**

EasyqMR is an open-source software developed by Inbrain Lab, designed to simplify the analysis of MRI data and the generation of parametric maps. With EasyqMR, you can perform various tasks, including:

- **Two-dimensional visualization of primary images**
  - Easily visualize and explore your MRI data in 2D.

- **Brain extraction**
  - Automatically extract the brain region from MRI images for more focused analysis.

- **Coregistration of images**
  - Precisely align different MRI scans to enable comparative analysis.

- **Generation of T2 parametric map**
  - Quickly generate T2 parametric maps from your MRI data.

- **Two-dimensional visualization of parametric maps**
  - Visualize parametric maps in 2D for detailed analysis and interpretation.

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
