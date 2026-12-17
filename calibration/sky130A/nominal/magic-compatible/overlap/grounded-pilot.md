# Grounded `sky130A` overlap pilot

**The physical stack margin limits the original pilot.** The
[`28 µm` study](grounded-pilot-28um.md) repeats all four numerical
checks and tests the smallest and largest training rectangles.

At `16 µm` physical margin, mesh refinement,
linear solver tolerance and exterior padding stabilize at the alternative
`0.375 µm` target edge length with order three. Both changes in stack
margin exceed budget for `met2`–substrate coupling. Keep the eight-rectangle
fit on hold.

The [pilot](pilot-patterns.pb.json) aligns `6 × 8 µm` plates on `met1` (`A`)
and `met2` (`B`). The [workflow](workflow-palace.pb.json) from
[#715](https://github.com/iic-jku/kpex/pull/715) uses a `16 µm` physical
stack margin and adds `16 µm` of background on all six sides up to the
grounded box. The mesh series use linear solver tolerance
`1e-10` and fixed-mesh error estimator tolerance `1e-2`.

## Order-three mesh refinement

The [pilot commands](README.md#pilot-before-the-full-matrix) use one job,
one MPI rank and one solver thread on CPU 0. The process tree has a
`5 GiB` hard limit, swap disabled, a `900 s` solver timeout and a
`1200 s` guard deadline. The [receipts](evidence/palace-grounded-pilot/resources)
give peak sampled memory in MiB, including export and collection.

| Edge size (µm) | Maximum size (µm) | Elapsed (s) | Tree RSS | Cgroup working set | Outcome |
| ---: | ---: | ---: | ---: | ---: | --- |
| 0.60 | 6.0 | 118.615 | 2333.3 | 3457.1 | Completed |
| 0.45 | 4.5 | 100.210 | 3028.4 | 3837.5 | Completed |
| 0.30 | 3.0 | 61.746 | 4052.7 | 4805.8 | Stopped by guard |
| 0.375 | 3.75 | 119.236 | 3659.8 | 4553.1 | Completed |

The third run reached `173,128` tetrahedra and crossed the `4608 MiB`
working-set threshold. The RSS threshold is `4096 MiB`. The cgroup
recorded no new out-of-memory kill. The [stopped run](evidence/palace-grounded-pilot/stopped.tar.xz)
retains its last `RUNNING` checkpoint because the guard stopped the whole
process tree. No partial result enters the study.

The retry used `mesh_scale = 1.25` in place of the workflow's `1`. Its
127,175 tetrahedra fit under the same guard. Both successive mesh changes
passed. The largest fractions of the entry-wise allowance were `0.127`
and `0.121`, using the finest completed mesh as the reference for both.

## Order-three couplings and charge checks

For each pair `X`–`Y`, the table gives positive coupling `−C[charge ← excitation]`
in aF. The field-energy matrix is symmetric by construction. The two charge
directions come from enclosing-surface flux divided by the recorded excitation
voltage (`19.40954181355 V`), without symmetrization.

| Target edge length (µm) | Pair | Field energy | Charge `X ← Y` | Charge `Y ← X` |
| ---: | --- | ---: | ---: | ---: |
| 0.60 | `A`–`B` | 7827.652657 | 7814.444102 | 7810.671481 |
| 0.60 | `A`–`subs` | 1959.933499 | 1963.000577 | 1959.789010 |
| 0.60 | `B`–`subs` | 871.851214 | 875.504736 | 872.275837 |
| 0.45 | `A`–`B` | 7807.818083 | 7810.663376 | 7813.302232 |
| 0.45 | `A`–`subs` | 1958.346860 | 1961.650770 | 1958.456693 |
| 0.45 | `B`–`subs` | 871.345042 | 873.829902 | 871.674861 |
| 0.375 | `A`–`B` | 7808.066351 | 7822.819443 | 7826.343617 |
| 0.375 | `A`–`subs` | 1958.034824 | 1962.647884 | 1958.035194 |
| 0.375 | `B`–`subs` | 871.237280 | 875.948187 | 871.634309 |

The last step changed the `A`–`B` energy coupling by `+0.248268 aF`
and the two charge estimates by `+12.156067 aF` and `+13.041385 aF`.
All nine native CSV files match the
[fixed-stack comparison](fixed-stack-comparison.md) byte for byte.

Each value below is the largest error divided by its own allowance over the
native matrix. The allowance is the greater of `2 aF` and `2%` of the larger
directed magnitude for reciprocity, or of the field-energy magnitude for
agreement. Values above `1` fail.

| Target edge length (µm) | Enclosing reciprocity | Enclosing vs energy | Direct reciprocity | Direct vs energy |
| ---: | ---: | ---: | ---: | ---: |
| 0.60 | 0.184 | 0.316 | 5.012 | 5.057 |
| 0.45 | 0.123 | 0.287 | 3.448 | 3.490 |
| 0.375 | 0.246 | 0.277 | 3.155 | 3.192 |

## Independent refinement checks

The [order-three study](evidence/palace-grounded-pilot/order-three-study.pb.json)
retains the original `2 aF` floor and `2%` relative tolerance. For each
entry, divide the magnitude of the change by the larger of that floor and
`2%` of its final magnitude. The [report](evidence/palace-grounded-pilot/order-three-qualification.pb.json)
checks 16 entries per step across both derivations. The two most recent
changes must each pass for every tracked entry.

| Control | Successive values | Largest fraction of allowance per step | Result |
| --- | --- | --- | --- |
| Target edge length (µm) | 0.60, 0.45, 0.375 | 0.127, 0.121 | Pass |
| Linear solver tolerance | `1e-6`, `1e-8`, `1e-10` | 0.0004, <0.00001 | Pass |
| Exterior padding (µm) | 4, 8, 12, 16 | 1.413, 0.889, 0.615 | Pass |
| Physical margin (µm) | 8, 12, 16 | 3.707, 2.070 | Incomplete |

The first padding change and both margin changes miss the allowance in
both directions of `B`–`subs` for field energy and enclosing charge. The
other two pairs pass throughout. The final padding change passes even
though the change in `subs ← B` is `10.728 aF`. The `10 aF` budget on fit
residuals applies separately.

With padding held at `16 µm`, the `B`–`subs` field-energy coupling rises
from `771.612` through `835.161` to `871.237 aF`. The last step alone is
`36.076 aF` against `17.425 aF` allowed. Extending the physical window
changes the finite substrate and dielectric bodies. Adding exterior
background leaves those bodies fixed.

## Larger physical margins at a fixed coarse mesh

A separate [margin series](evidence/palace-grounded-pilot/larger-margin-qualification.pb.json)
returns to the original `0.6 / 6 µm` order-three mesh settings to leave room
for a larger volume. It reuses `p3-mesh-coarse` and changes only
`domain_margin_um` in the pilot specification. Exterior padding remains
`16 µm`.

| Margin (µm) | `A`–`B` energy (aF) | `A`–`subs` energy (aF) | `B`–`subs` energy (aF) | Largest fraction of allowance |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 7827.653 | 1959.933 | 871.851 | — |
| 20 | 7828.075 | 1964.956 | 895.182 | 1.262 |
| 24 | 7827.652 | 1968.176 | 911.792 | 0.898 |
| 28 | 7829.611 | 1970.625 | 924.365 | 0.720 |

The final two changes pass all 16 entries. This establishes margin
stabilization on the coarse mesh only. The [`28 µm` follow-up](grounded-pilot-28um.md)
uses this same reference for independent mesh, tolerance and exterior
padding checks.

## Enclosing-surface placement

At `0.375 µm` edge length and `16 µm` margin, vary the enclosure
clearances with the two [placement probes](README.md#pilot-before-the-full-matrix)
at `mesh_scale = 1.25`. Both placements pass the matrix checks.
The probes remesh the domain. They remain outside formal qualification.

| Clearance factor | `A`–`B` energy (aF) | `A ← B` charge (aF) | `B ← A` charge (aF) |
| ---: | ---: | ---: | ---: |
| 0.75 | 7808.263 | 7800.997 | 7803.480 |
| 1.00 | 7808.066 | 7822.819 | 7826.344 |
| 1.25 | 7810.353 | 7832.602 | 7838.989 |

Across the three placements the energy coupling spans `2.287 aF`.
The two charge estimates span `31.605` and `35.509 aF`. These differences
matter when interpreting a fit to field energy alone.

## Why order two fails

The [order-two study](evidence/palace-grounded-pilot/order-two-study.pb.json)
uses the original mesh sizes. Both changes pass the same numerical limits,
but [qualification](evidence/palace-grounded-pilot/order-two-qualification.pb.json)
reports `REJECTED`. Charge on `B` from exciting `subs` disagrees with field
energy at every level. That pair also fails reciprocity at `0.60 µm` and
`0.30 µm`. The table gives the largest fraction of the applicable allowance
for each check.

| Target edge length (µm) | Change from previous mesh | Enclosing reciprocity | Enclosing vs energy |
| ---: | ---: | ---: | ---: |
| 0.60 | — | 1.340 | 1.406 |
| 0.45 | 0.247 | 0.960 | 1.040 |
| 0.30 | 0.393 | 1.293 | 1.346 |

## Why the `ZeroCharge` warning appears

In the [saved runs](evidence/palace-grounded-pilot/collections.tar.xz),
`Palace v0.19.0-541-gbe4b5d36` warns about attributes `1, 3, 2`. Its
[`BoundaryData` parser](https://github.com/awslabs/palace/blob/be4b5d36ffe77933d4dbf86209d2bf21a2059fe3/palace/utils/configfile.cpp#L1204-L1271)
omits terminal attributes from the list used by
[`CheckMesh`](https://github.com/awslabs/palace/blob/be4b5d36ffe77933d4dbf86209d2bf21a2059fe3/palace/utils/geodata.cpp#L3759-L3800).
The [electrostatic operator](https://github.com/awslabs/palace/blob/be4b5d36ffe77933d4dbf86209d2bf21a2059fe3/palace/models/laplaceoperator.cpp#L103-L124)
adds terminals to the Dirichlet conditions separately. The solver logs confirm
`4, 1-3` and convergence for all three excitations.

The resolved configuration and mesh identify `1`–`3` as `subs`, `A`, `B` and
`4` as the outer ground. Together they cover every one-sided tetrahedron
face (6,882, 10,078 and 12,836 on the completed order-three meshes).
Enclosing surfaces `5`–`7` are internal,
with two adjacent tetrahedra per triangle. The outer ground can carry
induced charge, so the three-terminal matrix need not have zero row sums.

The `0.60 µm` and `0.375 µm` input metadata each count one more node than
the exported mesh and solver log (14,560 and 24,083 actual vertices).
The `0.45 µm` counts agree at 19,560.
The archive preserves the original input metadata
from before the [node count correction](https://github.com/iic-jku/kpex-plugin-gmsh/pull/10).
Keep one exporter revision throughout a linear-tolerance series because
its mesh statistics are part of the checked input.

## Offline replay

The runs used `KPEX 0.15.0`, `kpex-plugin-gmsh 0.4.0`,
`kpex-plugin-palace 0.5.0`, `Gmsh 4.12.1`, Python `3.12.3` and the
`KLayout 0.30.14` module in `IIC-OSIC-TOOLS df6a8e5882c3` on Linux
`aarch64`. Keep the original solver identity and binary digest in the
collections when replaying.

From the repository root with the matching plugins installed, verify
the [checksums](evidence/palace-grounded-pilot/SHA256SUMS) and run the
offline tests. The native CSV check also runs without solver plugins.

```sh
root=calibration/sky130A/nominal/magic-compatible/overlap/evidence/palace-grounded-pilot
(cd "$root" && shasum -a 256 -c SHA256SUMS)
poetry run pytest tests/calibration/overlap_study_test.py -k grounded_pilot
```

For CLI replay, use the [verified full archives](../replay.md#full-replay-with-local-archives).
Unpack `collections.tar.xz` into a
fresh directory, copy the three `*-study.pb.json` files alongside
`collected/` and run `kpex calibrate qualify --study <study> --out-dir <out>`
once per study with distinct output directories. Each invocation writes
a report and exits with status `1`. The two order-three cases are
`INCOMPLETE` and the order-two case is `REJECTED`.
