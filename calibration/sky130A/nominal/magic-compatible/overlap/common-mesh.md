# A shared mesh series for grounded overlap

**All three training rectangles tested here pass the four numerical
checks at `0.60 µm` target edge size.** The [full study](grounded-rectangle-study.md)
reuses their two coarser levels and checks all eight rectangles at
`0.603 µm` after the `2 × 10 µm` mesh failed to export at `0.60 µm`.
The [qualification report](evidence/palace-common-mesh/common-qualification.pb.json)
does not establish an overlap coefficient.

The [earlier study](grounded-pilot-28um.md#smallest-and-largest-training-rectangles)
found a problem with the `2 × 4 µm` training rectangle. At a `0.75 µm`
target edge size both substrate pairs failed reciprocity. At `0.60 µm`
both passed. The mesh checks below keep the aligned `met1` and `met2`
conductors, `28 µm` physical stack margin, `16 µm` grounded exterior
padding, order three and `1e-10` linear solver tolerance. Conductor
`A` is the lower plate and `B` the upper plate.

## A finer check on the small rectangle

The [small-rectangle study](evidence/palace-common-mesh/small-study.pb.json)
adds one mesh on either side of the passing `0.60 µm` result.
All couplings below are positive magnitudes in aF. The charge conductor
comes first. The last two columns give absolute differences between
enclosing-charge estimates in opposite directions.

| Edge (µm) | `A`–`B` energy | `A ← B` charge | `B ← A` charge | `A`–`subs` error | `B`–`subs` error |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.675 | 1484.840 | 1483.798 | 1473.665 | 1.918 | 1.083 |
| 0.600 | 1484.325 | 1478.629 | 1479.113 | 0.843 | 0.618 |
| 0.525 | 1479.830 | 1475.893 | 1476.184 | 0.602 | 0.302 |

The [mesh check](evidence/palace-common-mesh/small-qualification.pb.json)
passes all 16 entries on both steps. The largest changes use `18.45%`
and `15.19%` of their allowances. Each allowance is the greater of
`2 aF` and `2%` of the magnitude of the corresponding final entry.
The energy coupling moves by `4.495 aF` on the finer step.

The `0.525 µm` mesh already [exceeded the memory guard](grounded-pilot-28um.md#mesh-checks)
on the `6 × 8 µm` pilot. A fit needs common refinement settings so the
small plate's finer mesh remains an independent check.

## Shared controls

Use the passing `0.675` and `0.60 µm` sizes and their midpoint
`0.6375 µm` on the smallest, pilot and largest training rectangles.
Also check the full endpoint change against the same final allowances.
A midpoint can otherwise split an excessive change into two passing steps.

| Plate (µm) | Energy at 0.675 µm (aF) | At 0.6375 µm | At 0.60 µm | Largest fractions per step | Full interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 × 4 | 1484.840 | 1485.256 | 1484.325 | 0.277, 0.114 | 0.184 |
| 6 × 8 | 7852.181 | 7843.262 | 7829.611 | 0.139, 0.333 | 0.383 |
| 6 × 12 | 11630.066 | 11613.319 | 11593.273 | 0.308, 0.317 | 0.624 |

All three mesh series pass, including the direct endpoint comparison
for every tracked entry. The largest fraction in the last column
comes from `B ← subs` on the largest plate. Its charge estimate moves by
`14.667 aF` against `23.498 aF` allowed.

The first three numerical columns show mutual field-energy couplings.
Their endpoint changes are `0.516`, `22.571` and `36.794 aF` in magnitude.
A change larger than `10 aF` may affect a fit decision. Only a fit and
its refinement sensitivity can establish how those changes propagate to
the area coefficient and holdout residuals.

## Numerical qualification

The [common study](evidence/palace-common-mesh/common-study.pb.json)
checks the mesh series and three other controls against the same
`0.60 µm` solve for each plate. Use the same `2 aF` floor and `2%` relative
allowance for all four axes. Each change covers both plate diagonals
and both directions of all three pairs for energy and charge.

| Plate (µm) | Margin 20 → 24 µm | Margin 24 → 28 µm |
| --- | ---: | ---: |
| 2 × 4 | 0.809 | 0.578 |
| 6 × 8 | 0.898 | 0.720 |
| 6 × 12 | 0.925 | 0.717 |

Each column gives the largest fraction of the allowed change. All six
maxima involve the upper plate and substrate. The `6 × 8 µm` series
retains the failed `16 → 20 µm` margin step. Only the last two steps
determine stabilization and supply the alternative margins for refitting.

Every exterior padding step passes, using at most `64.24%` of an
allowance. No linear solver tolerance step uses more than `0.04%`.
For every axis, both alternative settings used by the fitter are
shared across all three rectangles.

## Sensitivity to enclosing-surface placement

The [earlier placement check](grounded-pilot-28um.md#enclosing-surface-placement)
on the `6 × 8 µm` pilot spans `37.853 aF` in energy coupling. The nearer
placement fails the matrix checks. Between the two passing placements,
moving the surfaces outward by a factor of `1.25` changes the coupling
by `−11.161453 aF`. This includes the effect of remeshing.

How much would that one change matter to the
[planned fit](README.md#experiment)? Hold every other measurement fixed.
The least-squares solution is linear in the measured couplings. Use the
six training rows with columns for area, perimeter and a constant.
Solve for the change in the three coefficients with the pilot change
on its own row and zero on the other five.

- The fitted area coefficient changes by `−0.132302 aF/µm²`
- The largest change in a training residual is `+8.351044 aF` on the pilot
- The predicted couplings on the `3 × 9` and `5 × 6 µm` holdouts change
  by `−0.934130` and `−1.782064 aF`, respectively

Residuals use prediction minus measurement. These changes isolate one row.
The [full placement check](grounded-rectangle-study.md#surface-placement)
moves all eight sets of surfaces together and refits the six training rows.

## Reproduction

Use the [same software](grounded-pilot.md#offline-replay) and
[grounded setup](grounded-pilot-28um.md#reproduction) as the previous pilot.
Start with the three named patterns in the [workflow](workflow-palace.pb.json).
Change one control at a time, keeping the others at their reference values.

- Set `mesh_scale` to `2.25`, `2.125` and `2` for the common series.
  This scales both the `0.3 µm` target edge size and the `3 µm` maximum
- For the finer small-plate check use `2.25`, `2` and `1.75`
- Use `20`, `24` and `28 µm` for the physical margin
- Tighten `linear_solver_tolerance` from `1e-6` to `1e-8` and `1e-10`
- Increase exterior padding through `4`, `8`, `12` and `16 µm`

The [receipts](evidence/palace-common-mesh/resources) cover 20 new
single-rank runs under the same `5 GiB` hard memory limit with swap disabled.
The maximum process-tree RSS was `3812.0 MiB` and the largest sampled
working set was `4440.0 MiB`, below the `4096` and `4608 MiB` stops.
The [new archive](evidence/palace-common-mesh/collections.tar.xz) supplements
the [first](evidence/palace-grounded-pilot/collections.tar.xz) and
[second](evidence/palace-28um/collections.tar.xz) pilot archives.

With the `Palace` plugin installed, verify the checksums and replay from the
repository root without launching a solver.

```sh
root=calibration/sky130A/nominal/magic-compatible/overlap/evidence/palace-common-mesh
(cd "$root" && shasum -a 256 -c SHA256SUMS)
poetry run pytest tests/calibration/overlap_study_test.py -k common_mesh
```

For CLI replay, use the [verified full archives](../replay.md#full-replay-with-local-archives).
Unpack the three archives together in a fresh directory.
Copy both `*-study.pb.json` files alongside `collected/` and run
`kpex calibrate qualify --study <study> --out-dir <out>` with a separate
output directory for each. The finer check exits with status `1`. Its
mesh stabilizes but the other axes have no measurements at `0.525 µm`.
The common study uses 31 collections and exits with status `0`.
