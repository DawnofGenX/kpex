# How physical stack margin affects the substrate fit

**Retain the nominal `met1` row.** The smallest achievable worst absolute
error is `11.938 aF` on the eight narrow plates at a `64 µm` margin and
`16.624 aF` on the eight wide plates at `128 µm`. Both exceed the `10 aF`
budget. The wide training plates alone rule out the target at every
sampled margin from `24` through `128 µm`.

The [grounded study](grounded-rectangle-study.md) varied physical stack
margin up to `24 µm`. The extension keeps the exterior padding at `16 µm`,
the grounded outer boundary and the linear tolerance of `1e-10`. Narrow
plates use order three and a `0.525 µm` target edge length. Wide plates
use order two and `0.450 µm`. Five additional margins cover all 16 plates.
Three more cover the eight wide plates. The fits exclude the coarse pilots
on the largest plate of each range at `32 µm` and on the largest wide plate
at `80`, `96` and `128 µm`.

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
| 80 | — | — | 15.922 | 23.301 |
| 96 | — | — | 16.214 | 23.506 |
| 128 | — | — | 16.624 | 24.525 |

The narrow minimum spans just `0.115 aF` from `48` to `64 µm`.
Its identity uses the `5 × 6 µm` holdout. For the wide plates all
four terms come from training. At `128 µm` their discrepancy is
`33.248216 aF`. Half of that gives the exact minimum to the precision
shown, both on the six training plates and on all eight.

## Does the wide minimum converge?

Doubling the margin from `64` to `128 µm` raises the minimum by
`1.323024 aF`. The increases per `16 µm` are `0.621`, `0.292` and
`0.205 aF`. The last interval is twice as long as the preceding two.

An empirical fit of a constant plus an inverse margin to the five
points from `48` through `96 µm` predicts the last point within `0.029 aF`.
Including all six points gives an intercept of `17.917 aF` at zero inverse
margin. Replacing the margin by margin plus exterior padding gives
`18.388 aF`. Using inverse squared margin gives `16.836 aF`.

These estimates depend on the assumed trend. Changing the margin moves
the grounded boundary and remeshes the stack. The sampled errors flatten,
but they do not establish an infinite-domain value. Choosing a smaller
domain to improve the fit would confound boundary sensitivity with model error.

## Offline replay

The [first extension](evidence/palace-stack-margins/native.tar.xz) covers
82 runs and the [wide extension](evidence/palace-wide-margins/native.tar.xz)
adds 27. Both retain workflows, native measurements, manifests, solver
settings and resource receipts. The [earlier archive](evidence/palace-grounded-rectangles/native.tar.xz)
supplies the four smaller margins. The same software versions apply.
The following tests recompute the fits and bounds. With the `Palace`
plugin installed they also check both charge directions and run controls.

```sh
poetry run pytest tests/calibration/substrate_study_test.py -k 'stack_margin or grounded_substrate_bounds'
```
