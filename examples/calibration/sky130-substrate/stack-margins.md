# How physical stack margin affects the substrate fit

**Both plate ranges still exceed the `10 aF` budget.** At a `64 µm` margin
the smallest achievable worst absolute error is `11.938 aF` on the eight
narrow plates and `15.301 aF` on the eight wide plates. The wide result
continues to increase. The data do not establish an infinite-domain limit.

The [grounded study](grounded-rectangle-study.md) varied physical stack
margin up to `24 µm`. The extension keeps the exterior padding at `16 µm`,
the grounded outer boundary and the linear tolerance of `1e-10`. Narrow
plates use order three and a `0.525 µm` target edge length. Wide plates
use order two and `0.450 µm`. The two coarse `32 µm` pilots on the largest
plates are excluded from the fits. The remaining 80 solves add five
margins for each of the original 16 plates.

## Fit error and sensitivity

Each minimum uses the [four-plate identity](surface-probes.md#lower-bound-on-the-worst-absolute-residual)
to cancel area, perimeter and constant. A plane through three measurements,
shifted by half the signed gap, attains the bound on all eight plates at
each margin. The least-squares columns show the largest absolute residual
across the six training and two held-out plates after fitting only the six
training plates. All errors are in aF.

| Stack margin (µm) | Narrow minimum | Narrow least squares | Wide minimum | Wide least squares |
| ---: | ---: | ---: | ---: | ---: |
| 8 | 8.518 | 10.339 | 5.762 | 8.288 |
| 12 | 9.821 | 11.970 | 7.697 | 11.094 |
| 16 | 10.483 | 12.765 | 9.285 | 13.226 |
| 24 | 11.185 | 13.704 | 11.397 | 16.016 |
| 32 | 11.574 | 14.267 | 12.953 | 18.322 |
| 40 | 11.698 | 14.387 | 13.839 | 20.161 |
| 48 | 11.823 | 14.550 | 14.511 | 21.038 |
| 56 | 11.915 | 14.661 | 15.012 | 22.231 |
| 64 | 11.938 | 14.682 | 15.301 | 23.144 |

- Narrow minimum changes by `+0.092` and `+0.023 aF` in the last two steps, spanning `0.115 aF`. Its identity uses the `5 × 6 µm` holdout
- Wide minimum changes by `+0.501` and `+0.289 aF`, spanning `0.790 aF`. The four plates in the identity are all training cases, so the training set alone rules out the target
- Doubling the margin from `32` to `64 µm` raises the minimum by `0.363 aF` for narrow plates and `2.348 aF` for wide plates

The narrow error changes little over the last three points. The wide
error still depends on stack extent. A smaller simulated domain can make
the fit look better. Selecting a margin on that basis would confound
boundary sensitivity with model error. Retain the nominal `met1` row.

## Offline replay

The [archive](evidence/palace-stack-margins/native.tar.xz) retains both
workflows and 82 sets of native measurements, manifests, solver settings
and resource receipts. The [earlier archive](evidence/palace-grounded-rectangles/native.tar.xz)
supplies the four smaller margins. The same software versions apply.
The following tests recompute the fits and bounds. With the `Palace`
plugin installed they also check both charge directions and run controls.

```sh
poetry run pytest tests/calibration/substrate_study_test.py -k 'stack_margin or grounded_substrate_bounds'
```
