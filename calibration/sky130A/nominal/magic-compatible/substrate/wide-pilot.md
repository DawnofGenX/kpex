# Wide `met1` substrate pilot

**The smallest wide plate passes numerical qualification at order two
and `0.375 µm` target edge size.** At the same settings the
[largest square](#largest-training-plate) reached the memory guard.
Both plates passed the [follow-up study](mesh-endpoints.md) at `0.45 µm`.
The [full wide study](grounded-rectangle-study.md) qualified all eight
plates at that setting and rejected the fit.

## Original order-three limit

The
[guard receipt](evidence/palace-wide-pilot/solve-resources.txt) records
a peak cgroup working set of `4635.2 MiB`, above the `4608 MiB` stop.
The process tree used up to `3459.3 MiB` of resident memory. These
measure different things. The working set includes other processes
in the same cgroup and excludes inactive file cache. The guard stopped
the run after `44.662 s`. Neither out-of-memory counter increased.

At order two the same mesh and two finer meshes completed. Mesh size, linear
solver tolerance, physical stack margin and exterior padding all stabilized
at a target edge length of `0.375 µm`. The guard stopped the attempt at the
formal workflow's target edge size of `0.3 µm` even at order two.
This pilot covers one rectangle. It cannot determine the area and perimeter
coefficients or establish feasibility for the other seven rectangles.

## Inputs and run conditions

The [reproduction commands](README.md#wide-plate-study) use the
`16 × 16 µm` training plate on the nominal `sky130A` stack with the
generated `mesh-coarse` options. The physical stack margin was `24 µm` and the exterior
padding was `16 µm` with a grounded outer boundary. The target mesh size at conductor
edges was `0.6 µm` and the maximum mesh size was `6 µm`.
The [native problem](evidence/palace-wide-pilot/palace.json) had
`133,608` tetrahedra and `626,559` degrees of freedom at order three.

- `KPEX 0.15.0` at `c02f8968930810dbdddf439cad7874b1d3afa435` on Linux `aarch64`
- `kpex-plugin-palace 0.5.0`, `kpex-plugin-gmsh 0.4.0` and `Palace v0.19.0-541-gbe4b5d36`
- One job, one MPI rank and one solver thread with the process tree pinned to CPU 0
- Hard cgroup limit of `5 GiB` with swap disabled
- Early stops at `4096 MiB` process-tree RSS or `4608 MiB` cgroup working set
- Solver timeout of `900 s` and process-tree deadline of `1200 s`

Two earlier attempts stopped during thread monitoring. The first counted
all three OS threads as solver threads. The second did not recognize the
kernel's suffixed polling routine. In the final attempt the two additional
threads were asleep with zero CPU ticks across all 195 samples. The native
configuration and mesh were byte-identical across attempts.

| Input | SHA-256 |
| --- | --- |
| `wide-pilot-patterns.pb.json` | `7ab0a0f0a44d142cec99cfbfa9286a7fb1aafd06c3e4d5226c27cff072d490f0` |
| `options/mesh-coarse.pb.json` | `77353f6449791dc3b4043200d1acb0ee9f4404717020beee55b7f0b102513384` |
| `config.json` | `5191d9e4c02b1e98e5dad6ae599db1b034072ace4b13221d1236e6e2dd32e848` |
| `mesh.msh` | `19e09cdfee951206c8e4a638e53c9dbaba223280ce5e9fec8477d5b19d54af82` |

At order three only one excitation reached the energy and flux files.
The [native log](evidence/palace-wide-pilot/solver-log.txt) records the
mesh setup. No partial result enters the numerical study.

## Order-two mesh refinement

The [collections](evidence/palace-wide-pilot/refinement/collections.tar.xz)
reuse the [order-two coarse solve](evidence/palace-wide-pilot/order-2).
The input receipt, three native CSVs, `palace.json` and resource
receipt match byte for byte.
Repeating `collect` also reproduced the coarse collection byte for byte.

To reproduce the series, copy the generated `options/mesh-coarse.pb.json`,
set `polynomial_order` to `2` and vary only `mesh_scale` over `2`, `1.5` and
`1.25`. Repeat the guarded command with the same prepared manifest and
a fresh output directory for each setting. The linear solver tolerance is
`1e-10` and the fixed-mesh error estimator tolerance is `1e-2`.

The [resource receipts](evidence/palace-wide-pilot/refinement/resources)
include export and collection. Memory columns give sampled peaks in MiB.

| Edge / maximum size (µm) | Tetrahedra | Degrees of freedom | Seconds | Tree RSS | Working set | Outcome |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 0.600 / 6.00 | 133,608 | 189,236 | 44.546 | 1990.8 | 3278.4 | Completed |
| 0.450 / 4.50 | 179,777 | 255,420 | 43.641 | 2597.3 | 3907.2 | Completed |
| 0.375 / 3.75 | 225,487 | 320,756 | 50.385 | 3189.7 | 3760.2 | Completed |
| 0.300 / 3.00 | 311,594 | 442,329 | 34.907 | 3455.2 | 4619.0 | Guard stop |

After the `0.3 µm` [attempt](evidence/palace-wide-pilot/refinement/stopped.tar.xz)
crossed the working-set threshold, the intermediate scale `1.25` was
chosen for the order-two reference. The stopped checkpoint remains
`RUNNING`. Neither out-of-memory counter increased.

### Coupling and charge checks

All values are in aF. The field-energy coupling is the negative native
Maxwell off-diagonal. At the finest completed mesh the plate diagonal is
`10220.739831 aF`, including `366.380850 aF` to the outer ground.
The two enclosing-surface estimates use the negative flux charge divided
by the recorded excitation voltage. The last column gives the absolute
reciprocity error when measuring directly on the conductors.

| Edge size (µm) | Field energy | `subs` ← `A` | `A` ← `subs` | Enclosing error | Direct error |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.600 | 9867.702055 | 9864.936370 | 9790.684847 | 74.252 | 573.569 |
| 0.450 | 9858.765537 | 9854.969133 | 9803.448266 | 51.521 | 440.870 |
| 0.375 | 9854.358980 | 9849.829546 | 9800.414142 | 49.415 | 353.633 |

The field-energy coupling decreased by `8.936518 aF` then `4.406557 aF`.
The [mesh check](evidence/palace-wide-pilot/refinement/qualification.pb.json)
tracks the plate diagonal and both substrate directions for each derivation.
The largest change relative to its own allowance was `6.51%` then `2.61%`.
The allowance is the greater of `2 aF` and `2%` of the reference magnitude.
Passing these checks does not establish a `10 aF` fit residual.

Across all three meshes, enclosing-surface charge agrees with energy to
within `0.95%` on every native entry. Direct conductor flux fails both
reciprocity and agreement with energy on every mesh. Only enclosing
surfaces supply the independent charge check.

## Numerical qualification

The [order-two qualification](evidence/palace-wide-pilot/refinement/qualification.pb.json)
covers the smallest training rectangle. It uses the eleven named settings
in the [wide workflow](workflow-wide-palace.pb.json) with two changes.
Set `polynomial_order` to `2` throughout and replace `mesh_scale = 1` with
`1.25` everywhere it occurs. Prepare the prescribed physical margins
separately. Keep the `16 µm` exterior padding fixed in the margin series
and the `24 µm` physical margin fixed in the padding series.

| Control | Successive values | Largest change as a percentage of its allowance |
| --- | --- | --- |
| Target edge length (µm) | 0.60, 0.45, 0.375 | 6.51%, 2.61% |
| Linear solver tolerance | `1e-6`, `1e-8`, `1e-10` | <0.01%, <0.01% |
| Exterior padding (µm) | 4, 8, 12, 16 | 22.27%, 16.56%, 12.16% |
| Physical margin (µm) | 8, 12, 16, 24 | 81.90%, 48.58%, 56.65% |

All steps pass. The final physical margin change still moves the substrate
charge under plate excitation by `111.591 aF` against `196.997 aF` allowed.
A fit tests residuals across geometries, including held-out plates, against
a separate `10 aF` budget. A single rectangle cannot establish that result.

## Enclosing-surface placement

Repeat the [placement probes](README.md#numerical-controls-and-surface-probes) at order two
and `mesh_scale = 1.25`. Only the clearances around `A` change. The
substrate enclosure keeps its `0.2 µm` clearance. The two diagnostic runs
pass the matrix checks and remain outside the refinement study.

| Clearance around `A` (µm) | Energy (aF) | `subs ← A` (aF) | `A ← subs` (aF) |
| ---: | ---: | ---: | ---: |
| 0.375 | 9855.340 | 9851.379 | 9790.667 |
| 0.500 | 9854.359 | 9849.830 | 9800.414 |
| 0.625 | 9854.607 | 9849.676 | 9822.658 |

The energy values span less than `1 aF` while the charge on the plate
under substrate excitation spans `31.992 aF`. The nearer placement used
a fresh run after the guard lost a thread while reading process statistics
during startup. No collection was available from that attempt.

## Largest training plate

The `36 × 36 µm` square has the largest area in the [training set](workflow-wide-palace.pb.json).
Select only `plate_36x36` from that specification and repeat the same
order-two mesh series. The two completed levels pass the matrix checks.
The reference reaches both guard limits. The [stopped runs](evidence/palace-wide-pilot/refinement/stopped.tar.xz)
include input metadata and partial solver outputs from this
reference and the `16 × 16 µm` plate at `0.30 µm`. Neither supplies a
qualified measurement.

| Edge size (µm) | Tetrahedra | Peak tree RSS (MiB) | Working set (MiB) | Energy coupling (aF) |
| ---: | ---: | ---: | ---: | ---: |
| 0.600 | 211,855 | 3036.7 | 3603.4 | 40594.098 |
| 0.450 | 282,523 | 3970.3 | 4429.1 | 40571.446 |
| 0.375 | 350,193 | 4174.1 | 4657.9 | Stopped |

Even the middle mesh leaves less than `126 MiB` of RSS headroom.
No out-of-memory counter increased. The smaller plate's qualification
cannot be transferred to this geometry. The [follow-up](mesh-endpoints.md)
reuses the two completed levels and adds a coarser mesh.

## Boundary warning and mesh counts

The [resolved configuration](evidence/palace-wide-pilot/config_resolved.json)
assigns attributes `1` and `2` to `subs` and `A`, and `3` to the outer ground.
`Palace` warns that `1–2` default to `ZeroCharge`. Its
[`BoundaryData` parser](https://github.com/awslabs/palace/blob/be4b5d36ffe77933d4dbf86209d2bf21a2059fe3/palace/utils/configfile.cpp#L1204-L1271)
omits terminal attributes from the list used by
[`CheckMesh`](https://github.com/awslabs/palace/blob/be4b5d36ffe77933d4dbf86209d2bf21a2059fe3/palace/utils/geodata.cpp#L3759-L3800).
The [electrostatic operator](https://github.com/awslabs/palace/blob/be4b5d36ffe77933d4dbf86209d2bf21a2059fe3/palace/models/laplaceoperator.cpp#L103-L124)
applies the terminal conditions separately. All three completed mesh logs
confirm Dirichlet attributes `3, 1-2` and convergence for both excitations.

Attributes `1–3` cover all one-sided tetrahedron faces on the three meshes
(11,582, 16,560 and 21,308). Every triangle on enclosing surfaces `4` and
`5` borders two tetrahedra. The mesh files and solver logs agree on
24,920, 33,683 and 42,309 vertices. The original exporter counted one,
zero and two additional nodes respectively. The archive preserves those
receipts from before the [node count correction](https://github.com/iic-jku/kpex-plugin-gmsh/pull/10).
Mesh refinement uses the tetrahedron counts, which agree.

## Offline replay

Recollection reproduced all 15 completed collections byte for byte
in the original environment. The two placement probes and the two
large-square results are diagnostics outside the eleven-collection
study. Verify the [checksums](evidence/palace-wide-pilot/SHA256SUMS)
from the repository root.

```sh
(cd calibration/sky130A/nominal/magic-compatible/substrate/evidence/palace-wide-pilot && shasum -a 256 -c SHA256SUMS)
```

Replay the [study](evidence/palace-wide-pilot/refinement/study.pb.json)
and verify the native couplings with the `Palace` plugin installed.
No field solve runs in this test.

```sh
poetry run pytest tests/calibration/substrate_study_test.py -k wide_pilot
```
