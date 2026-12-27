# EasyqMR architecture

## Follow a batch result

1. The `easyqmr-map` command enters `src/easyqmr/cli.py`. The loaders in `io/dicom.py` and `io/nifti.py` supply an EchoSeries. Check mask compatibility in `io/series.py`.
2. `application/analysis.py` calls `core/t2.py` and assembles the report. Keep signal fitting independent of file formats and widgets.
3. `io/export.py` writes maps and a report in a staging directory before renaming it. The NIfTI sform carries the affine, including shear. The qform is disabled.

For an unexpected value, compare the fitted array with the exported volume using `tests/test_t2.py` and `tests/test_io_pipeline.py`.

## Follow a desktop edit

The `easyqmr` command enters `main.py`. Start with `ui/window.py` for desktop actions and `ui/vtk_image.py` for image presentation.
Check `application/project.py` for object versions and dependencies, `application/preparation.py` for resampling and `io/project.py` for persistence.

For a displaced overlay, check spatial transforms in `core/spatial.py` before changing the viewer. Reproduce with an oblique affine in `tests/test_vtk_data.py`. For a result that changes after reopening, start with `tests/test_project_storage.py`.
