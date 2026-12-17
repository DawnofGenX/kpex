# Grounded `met1`–`met2` overlap on eight rectangles

**Keep the nominal `sky130A` overlap at `147.570 aF/µm²`.** The
[fit](evidence/palace-grounded-rectangles/fit-overlap.pb.json) accepts
`147.300 aF/µm²` for the grounded `Palace` study. Applying this coefficient
alone increases the production error on both holdouts. Moving the
integration surfaces outward changes the estimate by `+0.743 aF/µm²`,
more than the `−0.270 aF/µm²` change proposed for the table.

These are comparisons with a numerical model of the nominal stack.
They do not establish accuracy against silicon measurements.

## What was fitted

The lower `met1` plate `A` and upper `met2` plate `B` have equal dimensions
and coincident edges. Use the positive mutual coupling from the negative
off-diagonal of the field-energy Maxwell matrix. Fit the first six
rectangles by least squares and predict the two held-out rectangles.

With area in µm² and perimeter in µm, the fitted coupling in aF is

```text
C = 147.299855 × area + 28.284480 × perimeter − 32.048892
```

Only the area term maps to the ordered `met2`–`met1` overlap row.
The perimeter and constant absorb finite-plate effects in this experiment.
Residuals below are prediction minus solver coupling, in aF.

| Rectangle (µm) | Role | Field energy | Fit | Residual |
| --- | --- | ---: | ---: | ---: |
| 2 × 4 | Training | 1486.002 | 1485.764 | −0.239 |
| 2 × 10 | Training | 3592.090 | 3592.776 | +0.686 |
| 4 × 4 | Training | 2776.950 | 2777.300 | +0.351 |
| 4 × 10 | Training | 6653.346 | 6651.911 | −1.435 |
| 6 × 8 | Training | 7830.064 | 7830.310 | +0.246 |
| 6 × 12 | Training | 11591.390 | 11591.782 | +0.392 |
| 3 × 9 | Holdout | 4623.150 | 4623.875 | +0.725 |
| 5 × 6 | Holdout | 5008.879 | 5009.205 | +0.326 |

## Production holdouts

The [candidate specification](evidence/palace-grounded-rectangles/candidate-specification.pb.json)
replays the fit and applies the area term to a separate review scenario.
For these aligned rectangles, `KPEX/2.5D` predicts the plate-to-plate
coupling from area alone. The following residuals use the same field-energy
references as the fit. Both directions agree at the displayed precision.

| Rectangle (µm) | Coupling | Solver (aF) | Nominal residual (aF) | Candidate residual (aF) |
| --- | --- | ---: | ---: | ---: |
| 3 × 9 | `A`–`B` | 4623.150 | −638.760 | −646.054 |
| 3 × 9 | `A`–`subs` | 1344.329 | +227.986 | +227.986 |
| 3 × 9 | `B`–`subs` | 756.445 | +33.779 | +33.779 |
| 5 × 6 | `A`–`B` | 5008.879 | −581.779 | −589.883 |
| 5 × 6 | `A`–`subs` | 1371.347 | +206.489 | +206.489 |
| 5 × 6 | `B`–`subs` | 728.996 | −4.624 | −4.624 |

The mutual predictions decrease by `7.294` and `8.104 aF` where they
already underestimate the solver. Neither substrate branch changes.
The `10 aF` budget tests the three-term rectangle fit. It gives no such
bound on production extraction at coincident edges. The
[`MAGIC` compatibility baseline](https://github.com/iic-jku/kpex/issues/729)
and the [signed-overhang proposal](https://github.com/iic-jku/kpex/issues/736)
remain separate from this table experiment.

## Numerical qualification

All eight cases [stabilized](evidence/palace-grounded-rectangles/qualification.pb.json)
with order three, a grounded outer boundary and the reference levels
at the right of each series. Each step checks 16 entries across field
energy and enclosing charge. These include the two plate diagonals and
both directions of each of the three conductor pairs.

The columns give the largest absolute change as a fraction of the
allowance, the greater of `2 aF` and `2%` of the magnitude of the final
entry. The last column compares the first and last levels directly.

| Control | Levels | Successive steps | Full interval |
| --- | --- | --- | ---: |
| Target edge (µm) | 0.675 → 0.6375 → 0.603 | 0.742, 0.328 | 0.638 |
| Physical margin (µm) | 21 → 25 → 28 | 0.879, 0.711 | 1.522 |
| Linear tolerance | 1e-6 → 1e-8 → 1e-10 | 0.000362, 0.000005 | 0.000362 |
| Exterior padding (µm) | 6 → 10 → 13 → 16 | 0.542, 0.330, 0.256 | 1.116 |

The qualification rule requires two successive passing changes.
Over the full interval the upper plate's substrate charge changes by
`28.339 aF` against `18.615 aF` allowed for the `6 × 8 µm` margin series.
In the reverse direction it changes by `26.195 aF` against `23.469 aF`
for the `6 × 12 µm` padding series. These cumulative changes limit
what stabilization says about domain truncation.

### Refits

Refit all six training cases together at each of the two preceding
levels per axis. All training and holdout residuals pass the unchanged
`10 aF` budget. Mesh choice produces the largest coefficient shift,
`+0.630 aF/µm²`, even though both mesh steps pass.

| Changed control | Area (aF/µm²) | Largest absolute training residual (aF) | 3 × 9 (aF) | 5 × 6 (aF) |
| --- | ---: | ---: | ---: | ---: |
| Edge 0.675 µm | 147.883 | 1.914 | +0.685 | +0.741 |
| Edge 0.6375 µm | 147.930 | 2.711 | −1.045 | −1.777 |
| Margin 21 µm | 147.239 | 3.574 | +2.271 | +2.374 |
| Margin 25 µm | 147.288 | 3.931 | −0.418 | +2.134 |
| Tolerance 1e-6 | 147.300 | 1.435 | +0.725 | +0.326 |
| Tolerance 1e-8 | 147.300 | 1.435 | +0.725 | +0.326 |
| Padding 10 µm | 147.304 | 1.383 | +0.785 | +0.407 |
| Padding 13 µm | 147.304 | 1.391 | +0.739 | +0.439 |

## Surface placement

Scale every enclosing clearance for `A`, `B` and `subs` together by
`0.75` or `1.25`. Keep the conductors, materials, physical margin, exterior
padding, target edge size and solver tolerances fixed. The enclosing
surfaces partition the mesh. Moving them also remeshes the dielectric,
so even the field-energy estimate can move. These differences measure
the combined numerical sensitivity.

The table gives the change in mutual energy coupling relative to the
reference placement. All reference and farther matrices pass reciprocity
and charge–energy agreement. At the nearer placement, seven fail both
checks. All seven fail `B`–`subs` reciprocity and `4 × 4 µm` also fails
`A`–`subs` reciprocity.

| Rectangle (µm) | Nearer Δ (aF) | Farther Δ (aF) | Nearer maximum reciprocity error / allowance |
| --- | ---: | ---: | ---: |
| 2 × 4 | +6.503 | −6.678 | 0.745 |
| 2 × 10 | +13.746 | −24.417 | 1.205 |
| 4 × 4 | +18.224 | −9.469 | 2.068 |
| 4 × 10 | +28.985 | −21.367 | 1.553 |
| 6 × 8 | +33.892 | −11.727 | 1.489 |
| 6 × 12 | +41.974 | −14.721 | 1.736 |
| 3 × 9 | +20.664 | −18.770 | 1.701 |
| 5 × 6 | +16.956 | −11.350 | 1.214 |

Refit each complete set of six training plates and predict the two
holdouts. For charge estimates the arrow points to the conductor on
which flux is measured. All nearer fits include the failed probes to
show their effect. They are ineligible for coefficient selection.

| Placement | Estimate | Area (aF/µm²) | Largest absolute training residual (aF) | 3 × 9 (aF) | 5 × 6 (aF) |
| --- | --- | ---: | ---: | ---: | ---: |
| Reference | Energy | 147.300 | 1.435 | +0.725 | +0.326 |
| Farther | Energy | 148.043 | 1.629 | −0.434 | −1.390 |
| Nearer | Energy | 147.885 | 3.536 | −0.151 | +5.173 |
| Reference | `A ← B` | 146.306 | 4.418 | +2.781 | +3.185 |
| Farther | `A ← B` | 147.651 | 2.423 | +4.819 | −3.774 |
| Nearer | `A ← B` | 148.764 | 30.263 | −22.118 | +13.773 |
| Reference | `B ← A` | 146.378 | 8.455 | +6.006 | −11.285 |
| Farther | `B ← A` | 147.817 | 1.871 | +4.396 | +5.648 |
| Nearer | `B ← A` | 148.719 | 17.975 | −5.263 | +16.191 |

The two placements with passing matrices put the area estimate on
opposite sides of the installed coefficient. Despite small energy-fit
residuals, the reference `B ← A` charge refit misses the `5 × 6 µm`
holdout budget by `1.285 aF`. The placement and charge refits are
diagnostics outside the formal field-energy fit.

## Reproduction

Use the [pilot software and limits](grounded-pilot.md#offline-replay).
The same `Palace` binary, process stack, nominal selection and ordered
pair apply throughout. The [workflow](evidence/palace-grounded-rectangles/workflow.pb.json)
records all eight patterns, their roles and the ten controls per pattern.
The [study](evidence/palace-grounded-rectangles/study.pb.json) maps those
controls to individually collected runs.

For the mesh series, multiply both the `0.3 µm` target edge size and the
`3 µm` maximum by `2.25`, `2.125` and `2.01`. Use the last scale for
the other axes. For the two extra runs per plate, keep the reference
preparation and use the [nearer](evidence/palace-grounded-rectangles/surface-nearer.pb.json)
or [farther](evidence/palace-grounded-rectangles/surface-farther.pb.json)
options. Use one job, one solver thread and a verified `5 GiB` hard
limit with no swap. Retain the process-tree guard for export and solution.

### Why these settings

- `Gmsh` failed twice to recover the boundary mesh for `2 × 10 µm` at
  `0.60 µm`. All eight plates use `0.603 µm` for their
  reference to keep the numerical controls common
- At the revised scale, mesh export also failed for `6 × 12 µm` at a
  `20 µm` margin. Mesh-only checks ruled out margins of `22` and `24 µm`
  and padding of `4`, `8`, `9` and `12 µm` on at least one plate each
- The monitor could not verify a waiting state for one helper thread
  on the first `3 × 9 µm` reference. Only the repeat passed the guard
- Two nearer `6 × 8 µm` attempts reached `4612.7` and `4727.5 MiB` of
  container working memory and stopped at the `4608 MiB` guard. A separate
  container using the same image, limits, solver binary and mesh completed
  the probe with a peak working set of `3477.2 MiB`

The [excluded attempts](evidence/palace-grounded-rectangles/excluded.tar.xz)
include the export diagnostics, mesh checks and guard stops.
The [resource receipts](evidence/palace-grounded-rectangles/resources)
cover 90 new completed solves. Peak sampled process-tree RSS was
`3813.7 MiB` and the largest sampled working set was `4420.3 MiB`.
The two coarser meshes on each of the three [pilot plates](common-mesh.md)
supply the remaining six collections. The inputs predate the
[node count correction](https://github.com/iic-jku/kpex-plugin-gmsh/pull/10).
Use the mesh or solver log for vertex counts.

### Offline replay

Start at the repository root with the matching `Palace` calibration
plugin installed. These commands use archived collections and require
no field solver. The candidate export replays the saved qualification
and fit and runs `KPEX/2.5D` on the two holdouts. It writes a separate
catalog under the temporary directory.

For the CLI commands below, first [verify the full local archives](../replay.md#full-replay-with-local-archives).
The [compact replay tests](../replay.md#check-the-compact-evidence) work with the checkout alone.

```sh
e=calibration/sky130A/nominal/magic-compatible/overlap/evidence
b="$e/palace-grounded-rectangles"
work=$(mktemp -d)
for name in palace-grounded-pilot palace-28um palace-common-mesh; do
    (cd "$e/$name" && shasum -a 256 -c SHA256SUMS) || exit 1
    tar -xf "$KPEX_CALIBRATION_ARCHIVES/sky130-overlap--$name--collections.tar.xz" -C "$work" || exit 1
done
(cd "$b" && shasum -a 256 -c SHA256SUMS) || exit 1
for name in mesh-and-solver margin padding placement; do
    tar -xf "$KPEX_CALIBRATION_ARCHIVES/sky130-overlap--palace-grounded-rectangles--$name.tar.xz" -C "$work" || exit 1
done
cp "$b"/*.pb.json "$work/"
kpex calibrate export-candidate \
    --base-catalog kpex_protobuf/tech/sky130A/catalog.pb.json \
    --specification "$work/candidate-specification.pb.json" \
    --out-dir "$work/export"
```

The saved reports were produced on macOS. A Linux replay reproduced
all 90 new collections byte for byte. Small differences in minimum
eigenvalues and least-squares arithmetic change the report digests.
Both platforms accepted the fit and exported the same area coefficient
at the precision shown above.

Run `poetry run pytest tests/calibration/overlap_study_test.py -k grounded_rectangles`
to check the evidence inventory, refit the placements from native CSVs
and verify the candidate predictions. The placement probes stay outside
the four required axes.
