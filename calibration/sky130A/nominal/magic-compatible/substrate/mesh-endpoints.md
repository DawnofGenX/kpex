# Numerical checks on the largest `met1` substrate plates

**All four plates pass numerical qualification** for mesh refinement,
physical stack margin, linear solver tolerance and exterior padding.
Each pair uses common settings within its own size range. The
[full studies](grounded-rectangle-study.md) use those settings on all
eight rectangles per range.

The [narrow pilot](grounded-pilot.md#smallest-and-largest-training-rectangles)
reached the memory guard at `0.45 µm` on the `6 × 12 µm` plate. The
[wide pilot](wide-pilot.md#largest-training-plate) reached it at
`0.375 µm` on the `36 × 36 µm` square. Both stopped runs remain excluded.
Each follow-up compares the largest training plate with the earlier pilot
plate using a coarser reference.

## Controls

Use the nominal `sky130A` stack inside a grounded numerical box. Keep the enclosing
surfaces `0.5 µm` outside `A` and `0.2 µm` outside `subs`. Each
`mesh_scale` multiplies both the `0.3 µm` target edge size and the
`3 µm` maximum size.

| Study | Plates (µm) | Polynomial order | Mesh scales | Target edge sizes (µm) |
| --- | --- | ---: | --- | --- |
| [Narrow](evidence/palace-mesh-endpoints/narrow-study.pb.json) | 6 × 8, 6 × 12 | 3 | 2.5, 2, 1.75 | 0.750, 0.600, 0.525 |
| [Wide](evidence/palace-mesh-endpoints/wide-study.pb.json) | 16 × 16, 36 × 36 | 2 | 2.5, 2, 1.5 | 0.750, 0.600, 0.450 |

Each study specifies 22 runs. The four series share one reference per
plate, giving eleven settings. Hold the other controls at their final
values while varying one.

- Use the mesh scales above in order
- Tighten linear solver tolerance from `1e-6` to `1e-8` and `1e-10`
- Extend the physical stack margin through `8`, `12`, `16` and `24 µm`
- Increase exterior padding through `4`, `8`, `12` and `16 µm`

## Mesh refinement

The energy coupling is the negative native Maxwell off-diagonal in aF.
Each step checks the plate diagonal and both plate–substrate directions
for field energy and enclosing-surface charge. The last column gives the
largest fraction of the allowed change used at each step. Each entry's
allowance is the greater of `2 aF` and `2%` of its reference magnitude.

| Plate (µm) | 0.750 µm | 0.600 µm | Reference | Allowance used |
| --- | ---: | ---: | ---: | ---: |
| 6 × 8 | 2665.183 | 2662.618 | 2661.047 | 14.76%, 2.95% |
| 6 × 12 | 3671.164 | 3667.642 | 3665.908 | 14.59%, 6.97% |
| 16 × 16 | 9886.902 | 9867.702 | 9858.766 | 18.49%, 6.51% |
| 36 × 36 | 40626.289 | 40594.098 | 40571.446 | 6.35%, 2.80% |

The [narrow study](evidence/palace-mesh-endpoints/narrow-qualification.pb.json)
uses a new `6 × 12 µm` reference with 123,961 tetrahedra and a peak
process-tree RSS of `3564.7 MiB`. The [wide study](evidence/palace-mesh-endpoints/wide-qualification.pb.json)
reuses the `36 × 36 µm` mesh with 282,523 tetrahedra. That run reached
`3970.3 MiB`, only `125.7 MiB` below the RSS stop.

## Physical margin sensitivity

The field-energy coupling increases as the physical substrate and
dielectrics extend. These values in aF use fixed `16 µm` exterior padding.

| Plate (µm) | 8 µm | 12 µm | 16 µm | 24 µm | Final increase | Allowance |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 6 × 8 | 2522.455 | 2585.907 | 2621.807 | 2661.047 | 39.240 | 53.221 |
| 6 × 12 | 3487.736 | 3568.511 | 3614.582 | 3665.908 | 51.326 | 73.318 |
| 16 × 16 | 9493.565 | 9652.770 | 9747.042 | 9858.766 | 111.724 | 197.175 |
| 36 × 36 | 39639.834 | 40023.420 | 40265.200 | 40571.446 | 306.247 | 811.429 |

On both narrow plates the first margin change exceeds the allowance in
both directions for both derivations. The two final changes pass, as
required for stabilization. Both wide plates pass all three steps.

## Exterior padding and solver tolerance

Moving only the grounded outer boundary changes the coupling even when
the physical stack margin stays at `24 µm`. The last padding step from
`12` to `16 µm` increases the energy coupling by `7.237`, `9.781`,
`23.956` and `79.318 aF` in the same plate order as the table. Every
padding step passes. Across all four plates, the linear solver tolerance
steps use less than `0.05%` of each entry's allowance.

The final margin changes on all four plates exceed `10 aF`. That separate
budget applies to fit residuals and numerical refits across geometries.
The [refits across all settings](grounded-rectangle-study.md#fit-error-across-all-settings)
keep narrow and wide rectangles separate. Both fits target the same
`met1` substrate row.

## Offline replay

Use the [same software](grounded-pilot.md#offline-replay) as in the two
pilots. The [receipts](evidence/palace-mesh-endpoints/resources) cover 37
new runs with a single solver rank and thread, a `5 GiB` hard memory limit
and swap disabled. The `36 × 36 µm` run at `16 µm` physical margin reached
a working set of `4541.2 MiB` against the `4608 MiB` stop.

The [follow-up archive](evidence/palace-mesh-endpoints/collections.tar.xz)
supplements seven earlier runs from the [narrow](evidence/palace-grounded-pilot/collections.tar.xz)
and [wide](evidence/palace-wide-pilot/refinement/collections.tar.xz) archives.
With the `Palace` plugin installed, replay both studies from the repository root.

```sh
root=calibration/sky130A/nominal/magic-compatible/substrate/evidence/palace-mesh-endpoints
(cd "$root" && shasum -a 256 -c SHA256SUMS)
poetry run pytest tests/calibration/substrate_study_test.py -k substrate_mesh_endpoints
```

For CLI replay, use the [verified full archives](../replay.md#full-replay-with-local-archives).
Unpack all three archives together in a fresh directory.
Copy the two `*-study.pb.json` files alongside `collected/`. Run
`kpex calibrate qualify --study <study> --out-dir <out>` with a different
output directory for each study. Both return exit status `0` and report
`STABILIZED` for both cases.
