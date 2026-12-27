# Monoexponential T2 regression checks

The reference implementation is [core/t2.py](../src/easyqmr/core/t2.py).
It fits S(TE) = S0 exp(−TE/T2) with TE and T2 in milliseconds and S0 in input signal units.
The input to fit_t2 has echoes on the first axis. Provide at least three distinct finite positive times. Repeated echoes require explicit averaging.

The default fit starts from a log-linear estimate and uses bounded SciPy curve_fit on normalized signals.
The default T2 interval is 0.1 to 5000 ms with up to 2000 function evaluations.
The model has no additive baseline. The status map distinguishes exclusions, invalid signals, non-decaying signals, solver failures and estimates near a bound (np.isclose with rtol 1e-4).
Use only VALID voxels for quantitative summaries. Invalid map values are NaN.

## Reproduce the checks

After installing the dev extra, run:

```sh
uv run --no-sync python -m pytest -q tests/test_t2.py tests/test_io_pipeline.py tests/test_vtk_data.py
```

| Check | Expected behavior |
| --- | --- |
| Synthetic decay | Recover T2 and S0 within relative tolerance 1e-6 in test_recovers_t2_not_decay_rate |
| Echo permutation and scaling | Recover 80 ms and the input amplitude within relative tolerance 1e-5 |
| Invalid neighbors and boundary fits | Preserve valid neighboring fits and flag rejected estimates |
| Export and display | Preserve world geometry and check the exported report for identifiers |

RMSE is in signal units. R² measures agreement with the fitted curve and can be negative.
These numerical tolerances describe synthetic fixtures. Scanner bias, noise-floor effects and repeatability across acquisitions require separate measurements.
Record the acquisition protocol, reference values, software version and observed errors when reporting phantom results.
