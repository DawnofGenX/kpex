# Surface placement and the `met1`–substrate fit

**At all three placements, no choice of area, perimeter and constant
fits all eight plates within `10 aF` in either size range.** The narrow
training residuals meet the budget. Including the `5 × 6 µm` holdout
makes it impossible. The wide training data alone exceed the budget.

The [full grounded study](grounded-rectangle-study.md) supplies the
`0.500 µm` reference and checks the same bounds across all four refinement
series. The 32 extra probes test sensitivity to surface placement.

## Surface placement and mesh sensitivity

The enclosing surface around the `met1` plate `A` moved on all sides.
Its clearance was `0.375 µm` for the nearer probe and `0.625 µm` for the
farther one. The `subs` clearance stayed at `0.200 µm`. Both placements
used a `24 µm` physical stack margin, `16 µm` exterior padding, a grounded
outer boundary and a linear solver tolerance of `1e-10`. Moving the
integration surface also changes the dielectric mesh.

The fitted coupling is the negative off-diagonal of the native
field-energy matrix. The plate diagonal also includes coupling to the
outer ground. For each charge estimate, divide the negative flux through
the named conductor's enclosure by the excitation voltage on the other
conductor.
All 32 probes and 16 references passed the matrix checks with a `2%`
relative tolerance and a `2 aF` absolute floor.

The last three columns give the largest span across the three placements
over eight plates in each range, in aF. The arrows point from excitation
to measured charge.

| Range | Order | Target edge (µm) | Energy | `A ← subs` | `subs ← A` |
| --- | ---: | ---: | ---: | ---: | ---: |
| Narrow | 3 | 0.525 | 2.119 | 12.815 | 2.154 |
| Wide | 2 | 0.450 | 5.042 | 47.591 | 8.011 |

The largest energy spans occur on `6 × 12 µm` and `16 × 48 µm` respectively.
For the latter, the reference falls below both probes. Comparing just
the nearer and farther surfaces gives a smaller maximum of `4.820 aF`
on `36 × 36 µm`. Neither charge direction enters the fit.

## Field-energy measurements

Couplings are in aF and dimensions in µm. Each range uses its own six
training plates. All calculations use the unrounded native values.

| Role | Narrow plate | Nearer | Reference | Farther | Wide plate | Nearer | Reference | Farther |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| Training | 2 × 4 | 830.800541 | 830.716237 | 830.821088 | 16 × 16 | 9860.666045 | 9858.833333 | 9859.576674 |
| Training | 2 × 10 | 1667.917808 | 1666.977949 | 1666.786424 | 16 × 32 | 18047.290682 | 18043.301211 | 18044.106456 |
| Training | 4 × 4 | 1241.768484 | 1241.847578 | 1241.887802 | 16 × 36 | 20090.027747 | 20086.193450 | 20086.600048 |
| Training | 4 × 10 | 2429.465750 | 2428.742316 | 2428.420513 | 24 × 24 | 19704.771189 | 19701.753578 | 19701.940433 |
| Training | 6 × 8 | 2662.141250 | 2661.046901 | 2660.880061 | 16 × 48 | 26217.347327 | 26212.305030 | 26212.742764 |
| Training | 6 × 12 | 3667.831044 | 3665.934534 | 3665.712254 | 36 × 36 | 40576.688652 | 40571.868213 | 40571.868821 |
| Holdout 1 | 3 × 9 | 1886.630290 | 1885.270871 | 1885.157199 | 20 × 28 | 19291.205184 | 19287.688410 | 19288.208050 |
| Holdout 2 | 5 × 6 | 1899.833569 | 1898.778946 | 1898.871391 | 28 × 32 | 29123.938595 | 29119.136074 | 29119.625294 |

## Diagnostic fits

The least-squares fits give the holdouts zero weight.
For dimensions in µm the model is `C(W,L) = a WL + 2b(W+L) + c`.
Only `a` and `b` correspond to table entries. The signed constant `c`
accounts for a common offset across the finite rectangles.
Residuals are prediction minus measured coupling. The last three
columns are in aF.

| Range | Clearance (µm) | a (aF/µm²) | b (aF/µm) | c (aF) | Max absolute training residual | Holdout 1 | Holdout 2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Narrow | 0.375 | 29.16871 | 40.47211 | 120.254 | 9.5659 | −7.4904 | −14.1318 |
| Narrow | 0.500 | 29.16481 | 40.40497 | 121.222 | 9.7320 | −6.8803 | −13.7039 |
| Narrow | 0.625 | 29.17302 | 40.36761 | 121.713 | 9.6917 | −6.9503 | −13.8806 |
| Wide | 0.375 | 25.67112 | 50.14451 | 88.618 | 15.7135 | −12.8855 | −16.6533 |
| Wide | 0.500 | 25.67408 | 50.06988 | 90.758 | 16.0158 | −12.7360 | −16.0151 |
| Wide | 0.625 | 25.67309 | 50.07370 | 91.442 | 15.7214 | −12.7585 | −16.2474 |

All three wide fits have their largest absolute training residual on the
`24 × 24 µm` square.

Across the three clearances the fitted area term spans `0.00821 aF/µm²`
on narrow plates and `0.00296 aF/µm²` on wide plates. The two ranges
differ by about `3.50 aF/µm²` at each placement. They also use different
mesh sizes and polynomial orders.

## Lower bound on the worst absolute residual

For each range, one plate has the same area and perimeter as a weighted
average of three others. For example, the `24 × 24 µm` square has area
`576 µm²` and perimeter `96 µm`. Taking 54% of `16 × 16`, 30% of
`16 × 48` and 16% of `36 × 36` gives exactly those values. The weights
sum to one, so the constant term matches too. Every choice of the three
coefficients therefore satisfies these identities, with dimensions in µm.

```text
Narrow   C(5,6)   = [14 C(2,4)   +  7 C(2,10)  +  9 C(6,12)]  / 30
Wide     C(24,24) = [27 C(16,16) + 15 C(16,48) +  8 C(36,36)] / 50
```

Replace the predictions by the measured couplings and call the left
side minus the right side `Δ`. If every absolute residual is at most `E`,
the left side can be off by at most `E`. The right side is a weighted
average with positive weights, so it too can be off by at most `E`.
The triangle inequality gives **`E ≥ |Δ| / 2`**. A gap above `20 aF`
rules out the `10 aF` budget even if the fitting weights change.

| Range | Clearance (µm) | Measured left side (aF) | Weighted right side (aF) | Δ (aF) | Minimum worst error (aF) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Narrow | 0.375 | 1899.833569 | 1877.237054 | 22.596515 | 11.298257 |
| Narrow | 0.500 | 1898.778946 | 1876.409459 | 22.369487 | 11.184744 |
| Narrow | 0.625 | 1898.871391 | 1876.347016 | 22.524375 | 11.262187 |
| Wide | 0.375 | 19704.771189 | 19682.234047 | 22.537142 | 11.268571 |
| Wide | 0.500 | 19701.753578 | 19678.960423 | 22.793155 | 11.396577 |
| Wide | 0.625 | 19701.940433 | 19679.493245 | 22.447188 | 11.223594 |

The bound is attained in all six datasets. Interpolate the three
right-hand measurements exactly, then increase `c` by `Δ / 2`. This gives
residuals of `+Δ / 2` on those three plates and `−Δ / 2` on the left.
The other four residuals are smaller in magnitude in each dataset.
This construction checks the best possible error across all eight
measurements. It uses the narrow holdout only after fitting. The shipped
coefficients remain unchanged.

## Offline replay

The [native evidence](evidence/palace-surface-probes/native.tar.xz)
contains the two workflow snapshots, per-plate geometry and roles,
input receipts, solver manifests, native CSVs, collection records and
resource logs. The [reference archive](evidence/palace-grounded-rectangles/native.tar.xz)
supplies the middle placement. The probes use only `surface-nearer` and `surface-farther`
from each probe snapshot. Both archives omit meshes and cannot supply a formal
qualification or candidate export.

- `KPEX 0.15.0`, `kpex-plugin-palace 0.5.0` and `kpex-plugin-gmsh 0.4.0`
- `Palace v0.19.0-541-gbe4b5d36` on Linux `x86_64`, one job and one solver thread per worker
- `5 GiB` memory and combined memory-plus-swap limits under `cgroup v1`, swappiness zero and a stop on sampled swap use
- Peak sampled process-tree RSS of `4044.9 MiB` on the nearer `36 × 36 µm` probe against a `4096 MiB` stop
- Eight excluded attempts where the guard reported a process leaving the verified cgroup

From the repository root, verify the checksums and replay the fits and
bounds. The additional charge and control checks use the `Palace` plugin.
No field solver runs.

```sh
for name in palace-surface-probes palace-grounded-rectangles; do
    (cd "calibration/sky130A/nominal/magic-compatible/substrate/evidence/$name" && shasum -a 256 -c SHA256SUMS) || exit 1
done
poetry run pytest tests/calibration/substrate_study_test.py -k 'surface_probes or grounded_substrate'
```
