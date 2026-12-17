# Grounded `met1`–substrate rectangle study

**Retain the nominal `sky130A` substrate row for `met1`.** All 16 plates
reached `STABILIZED` on all four numerical axes. Both six-plate fits were
`REJECTED` at the declared `10 aF` residual budget. Even the best possible
choice of area, perimeter and constant leaves a worst absolute residual
of **11.185 aF** on the narrow set and **11.397 aF** on the wide set.

The narrow fit misses the `5 × 6 µm` holdout. The wide fit misses the
`24 × 24 µm` training square and both holdouts. The
[measurements and proof](surface-probes.md#lower-bound-on-the-worst-absolute-residual)
show why changing the fit weights cannot resolve either reference failure.

## Numerical qualification

The two studies use the [paired pilot settings](mesh-endpoints.md#controls)
on the same nominal stack. Each has eight plates and eleven settings per
plate, with one reference shared by all four axes. All 176 measurements
come from the same Linux `x86_64` solver build. The [32 additional probes](surface-probes.md)
move the integration surface and stay outside qualification.

The reference uses a `24 µm` physical stack margin, `16 µm` padding to the
grounded exterior, `1e-10` linear solver tolerance and enclosing surfaces
`0.500 µm` outside `A` and `0.200 µm` outside `subs`. The target edge size is
`0.525 µm` at order three for narrow plates and `0.450 µm` at order two for
wide plates.

Each step checks the plate diagonal and both substrate directions for
field energy and surface charge. The allowance for each entry is the
greater of `2 aF` and `2%` of its reference magnitude. The table shows
the largest percentage of that allowance used across entries and plates
at each successive step.

| Control | Narrow plates | Wide plates |
| --- | ---: | ---: |
| Mesh, `0.750 → 0.600 µm` then reference | 60.14%, 7.84% | 18.02%, 8.48% |
| Linear tolerance, `1e-6 → 1e-8 → 1e-10` | <0.04%, <0.001% | <0.04%, <0.001% |
| Stack margin, `8 → 12 → 16 → 24 µm` | 158.01%, 83.15%, 89.76% | 83.01%, 50.42%, 61.55% |
| Exterior padding, `4 → 8 → 12 → 16 µm` | 29.22%, 20.02%, 14.81% | 22.26%, 16.89%, 12.16% |

All eight narrow plates exceed their allowance on the first margin
step. The required final two steps pass on every axis. The final margin
step still increases field-energy coupling by `14.52–51.34 aF` on narrow
plates and `111.75–306.48 aF` on wide plates. Stabilization at this relative
tolerance leaves room for changes larger than the absolute fit budget.

## Fit error across all settings

Each row changes one control from the reference. The least-squares columns
give the largest absolute residual over six training and two held-out plates.
Only the six training values select the coefficients. The minimum columns
give the smallest possible worst error over all eight plates. All entries
are in aF. The [same two geometric identities](surface-probes.md#lower-bound-on-the-worst-absolute-residual)
give tight bounds at every setting.

| Setting | Narrow least squares | Narrow minimum | Wide least squares | Wide minimum |
| --- | ---: | ---: | ---: | ---: |
| **Reference** | **13.7039** | **11.1847** | **16.0158** | **11.3966** |
| Mesh `0.750 µm` | 14.1722 | 11.4453 | 14.1861 | 10.1428 |
| Mesh `0.600 µm` | 14.4566 | 11.5855 | 18.0656 | 12.5831 |
| Linear tolerance `1e-6` | 13.7039 | 11.1847 | 16.0158 | 11.3966 |
| Linear tolerance `1e-8` | 13.7039 | 11.1847 | 16.0158 | 11.3966 |
| Stack margin `8 µm` | 10.3387 | 8.5179 | 8.2884 | 5.7620 |
| Stack margin `12 µm` | 11.9698 | 9.8210 | 11.0940 | 7.6974 |
| Stack margin `16 µm` | 12.7651 | 10.4825 | 13.2265 | 9.2852 |
| Exterior padding `4 µm` | 13.3264 | 10.8832 | 12.8640 | 9.1301 |
| Exterior padding `8 µm` | 13.5204 | 11.0370 | 14.3892 | 10.2223 |
| Exterior padding `12 µm` | 13.6313 | 11.1265 | 15.3872 | 10.9432 |

The formal sensitivity report refits the two settings preceding the
reference on each axis. All eight refits per range exceed budget.
The `8 µm` margin and `4 µm` padding rows are additional diagnostics.
Only the wide least-squares fit at `8 µm` margin falls within budget.
Choosing that smaller physical stack would change the problem.

The minimum rises with physical margin in both ranges. From `16` to
`24 µm` it rises by `0.70 aF` on narrow plates and `2.11 aF` on wide
plates. The latter shift exceeds the wide reference's `1.40 aF` excess
over budget. The wide mesh series is also nonmonotonic. These data
establish an incompatibility at the measured settings. They do not
establish the limiting error at infinite extent or vanishing mesh size.

## Coefficients and surface placement

The [three placements](surface-probes.md#diagnostic-fits) give a much
smaller spread in the area estimate than changing plate range. The narrow
reference estimate of `29.165 aF/µm²` exceeds the [physical upper bound](study-report.md#physical-area-capacitance-check)
of `28.310 aF/µm²`. The wide estimate of `25.674 aF/µm²` is closer to the
series-layer value of `25.385 aF/µm²`.

The final stack margin step moves the fitted perimeter term from
`39.736` to `40.405 aF/µm` for narrow plates and from `48.800` to
`50.070 aF/µm` for wide plates. Changing only the linear solver tolerance
leaves both estimates unchanged at this precision.

## Production holdouts

The two fits target the same row, so each was exported independently
against the nominal catalog. Both decisions are `RETAIN_BASE_COEFFICIENTS`.
The base and candidate `KPEX/2.5D` predictions both use `26.009 aF/µm²`
and `36.253 aF/µm`. The finite-rectangle constant is absent in production.

The table reports each symmetric field-energy pair once. The saved
comparisons cover both directions. The residual is production prediction
minus solver coupling. The last column is the largest absolute change in
that coupling over the final two steps of any refinement axis, in aF.

| Plate (µm) | `Palace` (aF) | `KPEX/2.5D` (aF) | Residual (aF) | Relative | Largest step (aF) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3 × 9 | 1885.271 | 1572.315 | −312.956 | −16.60% | 29.576 |
| 5 × 6 | 1898.779 | 1577.836 | −320.943 | −16.90% | 29.790 |
| 20 × 28 | 19287.688 | 18045.328 | −1242.360 | −6.44% | 183.306 |
| 28 × 32 | 29119.136 | 27654.424 | −1464.712 | −5.03% | 244.615 |

The shipped row underpredicts every holdout relative to this solver.
Retention records the failed acceptance checks. Agreement with silicon
remains untested.

The [extended stack margin sweep](stack-margins.md) follows the same
narrow plates to `64 µm` and wide plates to `128 µm` at fixed exterior padding.

## Evidence and offline replay

The [compact archive](evidence/palace-grounded-rectangles/native.tar.xz)
contains both input workflows, native CSVs, collection records, solver
and resource receipts, study definitions, qualification and fit reports.
Each `candidate-fit.pb.json` is the corresponding `CalibrationCandidateFit`
from a separate export against the nominal catalog.

- `KPEX 0.15.0`, `kpex-plugin-palace 0.5.0`, `kpex-plugin-gmsh 0.4.0` and `Palace v0.19.0-541-gbe4b5d36`
- One job and one solver thread per worker under the [same limits as the probes](surface-probes.md#offline-replay)
- Peak sampled process-tree RSS of `3592.4 MiB` for narrow plates and `3996.5 MiB` for wide plates
- 23 excluded attempts where the guard reported a process leaving the verified cgroup, including three with a completion checksum
- Full return SHA-256 `179446d6a4901a53ee938bd88391e36d578386e90c6d88739f1c828c5ae14595`

The compact archive omits meshes. Use the complete collections for
`qualify`, `fit-substrate` and `export-candidate`. Both exports on macOS gave the same decisions
and holdout comparisons whether they used the original Linux reports or
reports regenerated on macOS. Floating-point differences in eigenvalues
and fit arithmetic change report digests.

From the repository root, recompute the fits and minimum errors without
a solver. With the `Palace` plugin installed the tests also check the
native charge directions, saved qualification steps and retained rows.

```sh
(cd calibration/sky130A/nominal/magic-compatible/substrate/evidence/palace-grounded-rectangles && shasum -a 256 -c SHA256SUMS)
poetry run pytest tests/calibration/substrate_study_test.py -k 'grounded_substrate or surface_probes'
```
