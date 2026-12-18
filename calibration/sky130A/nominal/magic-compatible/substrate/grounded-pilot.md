# Grounded `6 × 8 µm` substrate pilot

**All four numerical checks pass for the order-three pilot with a
`0.45 µm` target edge size and a `24 µm` physical stack margin.**
The [requested workflow](workflow-palace.pb.json) uses `0.30 µm` at its
reference setting. The memory guard stopped that run. This pilot covers
one training rectangle and supplies no new area or perimeter fit.

## Mesh refinement

Select only `plate_6x8` from the nominal `sky130A` substrate workflow.
Keep the `24 µm` physical stack margin, `16 µm` exterior padding, grounded
outer boundary, `1e-10` linear solver tolerance and `1e-2` fixed-mesh
error estimator tolerance. The enclosing surfaces are `0.5 µm` outside
the `met1` plate `A` and `0.2 µm` outside `subs`.

The [study](evidence/palace-grounded-pilot/study.pb.json) uses
`mesh_scale` values `2`, `1.75` and `1.5`. The intermediate setting was
added after the guard stop. The original `mesh-medium` run is the pilot
reference. Use its scale of `1.5` for the other refinement axes.

| Edge / maximum size (µm) | Tetrahedra | Degrees of freedom | Tree RSS (MiB) | Working set (MiB) | Outcome |
| ---: | ---: | ---: | ---: | ---: | --- |
| 0.600 / 6.00 | 99,468 | 467,022 | 2906.6 | 3934.0 | Completed |
| 0.525 / 5.25 | 115,584 | 543,240 | 3336.4 | 3743.1 | Completed |
| 0.450 / 4.50 | 135,094 | 635,863 | 3859.5 | 4474.8 | Completed |
| 0.300 / 3.00 | 238,903 | 1,123,702 | 4102.0 | 4464.1 | Guard stop |

The [receipts](evidence/palace-grounded-pilot/resources) give sampled peaks
under a `5 GiB` hard limit with swap disabled and one solver thread.
The [stopped run](evidence/palace-grounded-pilot/stopped.tar.xz) crossed
the `4096 MiB` process-tree RSS limit while the cgroup working set remained
below `4608 MiB`. Neither out-of-memory counter increased. The checkpoint
remains `RUNNING` and no terminal matrix was produced.

## Native plate–substrate coupling

The field-energy coupling is the negative Maxwell off-diagonal. At
`0.45 µm` the plate diagonal also includes `110.081 aF` to the outer
ground. The two charge estimates use enclosing-surface flux divided by
the recorded excitation voltage, with the sign reversed. The last two
columns give absolute reciprocity errors. All capacitances are in aF.

| Edge size (µm) | Field energy | `subs ← A` | `A ← subs` | Enclosing error | Direct conductor error |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.600 | 2662.617960 | 2662.598536 | 2668.280471 | 5.682 | 173.350 |
| 0.525 | 2661.047281 | 2661.107269 | 2667.559575 | 6.452 | 132.069 |
| 0.450 | 2660.604304 | 2660.738914 | 2665.892006 | 5.153 | 114.598 |

The energy coupling decreased by `1.571 aF` then `0.443 aF`.
The [mesh check](evidence/palace-grounded-pilot/qualification.pb.json)
tracks both directions and the plate diagonal for each derivation.
The largest change used `2.95%` then `3.13%` of its allowance, the greater
of `2 aF` and `2%` of the reference magnitude. Direct conductor flux fails
reciprocity on all three meshes and remains diagnostic.

All three logs show the [terminal warning](wide-pilot.md#boundary-warning-and-mesh-counts)
and confirm Dirichlet attributes `3, 1-2`. At `0.45 µm` the original input
records 25,410 nodes. Both the mesh and solver count 25,409. The
tetrahedron counts used for refinement agree.

## Numerical qualification

The [report](evidence/palace-grounded-pilot/qualification.pb.json)
records `STABILIZED`. All four series share the same final run and
check six entries at each step. The last column gives the largest
absolute change divided by its own allowance. Both final steps of
each series must pass.

| Control | Successive values | Largest fraction of allowance |
| --- | --- | --- |
| Edge size (µm) | 0.60, 0.525, 0.45 | 0.030, 0.031 |
| Linear solver tolerance | `1e-6`, `1e-8`, `1e-10` | 0.00015, <0.00001 |
| Physical margin (µm) | 8, 12, 16, 24 | 1.196, 0.676, 0.742 |
| Exterior padding (µm) | 4, 8, 12, 16 | 0.265, 0.185, 0.136 |

The first margin change fails for both directions in both derivations.
The energy coupling increases from `2521.815` to `2585.435`, `2621.096`
and `2660.604 aF`. The last step passes the `53.212 aF` numerical
allowance but moves the coupling by `39.508 aF`, nearly four times
the separate fit budget. The margin changes the physical substrate
and dielectric extent. Varying only the exterior padding moves the
grounded box and gives a final energy change of `7.235 aF`.

## Enclosing-surface placement

Copy the [placement probes](README.md#numerical-controls-and-surface-probes)
and set `mesh_scale` to `1.5` in both copies for a `0.45 µm` target edge
size. Run those options against the single-plate `plate_6x8` manifest
prepared at `24 µm` margin. Each probe changes all three clearances
around `A` and remeshes the domain. The substrate clearance stays
at `0.2 µm`.

| Plate clearance (µm) | Energy (aF) | `subs ← A` (aF) | `A ← subs` (aF) |
| ---: | ---: | ---: | ---: |
| 0.375 | 2661.160 | 2661.259 | 2666.792 |
| 0.500 | 2660.604 | 2660.739 | 2665.892 |
| 0.625 | 2660.736 | 2660.842 | 2660.967 |

All three placements pass the matrix checks. The energy coupling spans
`0.556 aF` and the two enclosing-charge estimates span `0.520` and
`5.824 aF`. The two additional placements remain diagnostic.

## Smallest and largest training rectangles

Use the `plate_2x4` and `plate_6x12` patterns from the workflow with the
same order, domain and solver settings. These checks cover only the
endpoints of the pilot mesh series.

| Rectangle (µm) | Edge size (µm) | Energy (aF) | `subs ← A` (aF) | `A ← subs` (aF) | Peak tree RSS (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 × 4 | 0.60 | 830.736 | 830.768 | 833.363 | 2534.5 |
| 2 × 4 | 0.45 | 830.406 | 830.370 | 830.502 | 3354.1 |
| 6 × 12 | 0.60 | 3667.642 | 3667.650 | 3670.435 | 3105.5 |
| 6 × 12 | 0.45 | Stopped | — | — | 4122.0 |

The three completed matrices pass the reciprocity and energy checks.
The [fourth run](evidence/palace-grounded-pilot/resources/solve-plate_6x12--mesh-medium.resources.txt)
stopped at the RSS limit with a `4418.0 MiB` working set. Its checkpoint
and log for the 144,667-tetrahedron mesh are in the [same archive](evidence/palace-grounded-pilot/stopped.tar.xz)
as the finer pilot attempt. Neither rectangle completed two mesh changes
in this pilot. The [follow-up](mesh-endpoints.md) checks the largest
plate with a coarser reference.

## Offline replay

The [wide pilot](wide-pilot.md#inputs-and-run-conditions) lists the software
versions and solver limits. These collections use the same versions.
Keep the exporter revision fixed across the tolerance series because
its node count is part of the checked input.

From the repository root verify the [checksums](evidence/palace-grounded-pilot/SHA256SUMS)
and replay the [collections](evidence/palace-grounded-pilot/collections.tar.xz)
offline with the `Palace` plugin installed.

```sh
(cd calibration/sky130A/nominal/magic-compatible/substrate/evidence/palace-grounded-pilot && shasum -a 256 -c SHA256SUMS)
poetry run pytest tests/calibration/substrate_study_test.py -k grounded_pilot
```
