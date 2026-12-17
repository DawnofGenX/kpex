# SKY130 `met1`–`met2` directional fringe study

This study for [#684](https://github.com/iic-jku/kpex/issues/684) separates the
`met1`→`met2` and `met2`→`met1` sideoverlap rows using finite, asymmetric rectangles on the nominal
`sky130A` stack. The [pilot report](pilot-report.md) records the qualification of one geometry.
Both margin changes at the initial `16 µm` reference exceeded budget. At `24 µm` the
`met2`–substrate pair failed reciprocity on two meshes. The [panel refinement study](panel-refinement.md)
found three finer settings that passed reciprocity.

[Rechecking the pilot](requalification.md) at `-m 0.0001171875` still found
an excessive mesh change in substrate charge under `met2` excitation.
At `24 µm` the [charge-density replay](substrate-charge.md) shows that
the changes on the top and bottom substrate faces partly cancel.

At a [`28 µm` margin](margin-28um.md) both final margin changes pass,
but the reference matrix fails `met2`–substrate reciprocity.
Keep the full `FasterCap` study on hold. Its workflow retains the pilot controls.

The [grounded `Palace` study](grounded-study.md) completed all 160 solves.
Both substrate pairs passed. Three layouts failed mutual charge checks
and passed [two finer mesh sequences](grounded-study.md#finer-mesh-checks).
The original stabilized training subset alone rules out the `10 aF` budget
with the nominal overlap. Retain both directional coefficients.
The [next workflow](grounded-study.md#common-reference-workflow) uses
one finer reference for every layout and refinement axis.

## Geometry and fit

Each case contains two rectangles with a shared Y interval. Conductor `A` is the `met1` edge, from
`x = 0` to its width. Conductor `B` is the `met2` receiver, starting at `A`'s right edge plus the
signed offset. Both conductors have the listed finite length. Preparation uses the nominal vertical
stack with `met1` below `met2`, the substrate as the common reference conductor, and no vias or
additional signal conductors.

| Role | `met1` width (µm) | `met2` width (µm) | Signed offset (µm) | Relationship |
| --- | ---: | ---: | ---: | --- |
| Training | 1.38 | 0.46 | −0.23 | Partial overlap |
| Training | 0.46 | 1.38 | +1.15 | Positive gap |
| Training | 0.69 | 1.38 | −0.46 | Partial overlap |
| Held out by offset | 0.46 | 0.69 | −0.92 | Partial overlap |

Unequal widths and both width orderings change the two edge-to-receiver weights independently. The
production fringe integral gives a rank-2, column-normalized design matrix with condition number
about `2.825` for the three training sections. The geometry test checks this matrix directly. Every
receiver strip remains strictly inside the nominal `8 µm` side halo. These are ideal extraction
geometries selected for identifiability. They do not claim routed-layout design-rule compliance.

Each cross section has lengths `4`, `8`, and `16 µm` for its length fit, plus a `12 µm` length
holdout between the training lengths. The complete `−0.92 µm` offset group is also held out of the
joint directional-coefficient fit. Its three training lengths still determine its own distributed
coupling and end correction. Those are checked at length `12 µm` and against the fitted directional
model. The length holdout checks finite-length modeling. It does not train either directional
coefficient.

The fixed overlap input is the nominal `met2`-over-`met1` area coefficient, `147.570 aF/µm²`. It is
bound from the `overlaps` table in
[`scripts/gen_tech_pb/sky130A.py`](../../../scripts/gen_tech_pb/sky130A.py#L418-L438). The values come from the
[SKY130 process-parasitics table][sky130-parasitics-source]. This fixed area term is subtracted
before fitting the directional sideoverlap coefficients. The two directional rows are fit targets,
not fixed inputs.

Every case records the native `A`↔`B`, `A`↔`subs`, and `B`↔`subs` pairs in both matrix directions.
These substrate checks make the conductor-to-substrate entries inspectable during qualification.
They do not add substrate coefficients to the fringe fit. The fit residual budget is `10 aF`.
Numerical qualification allows the greater of `2 aF` and `2%` of the reference entry. These limits
have different purposes.

## Generate and prepare

The `FasterCap` workflow contains 16 geometries and seven named runs. Three runs vary mesh area,
three vary GMRES tolerance including the reference, and three vary physical stack margin including
that same reference. The full matrix therefore plans `112` solver invocations. Preparation is shared
by the three unique margins and creates `48` prepared geometry cases. Makefile generation and
preparation do not run a solver.

```sh
kpex calibrate makefile \
  --specification examples/calibration/sky130-fringe/workflow-fastercap.pb.json \
  --out-dir met1-met2-fringe
make -C met1-met2-fringe help

# Geometry-only pilot preparation
kpex calibrate prepare --pdk sky130A \
  --patterns examples/calibration/sky130-fringe/pilot-patterns.pb.json \
  --out-dir met1-met2-fringe-pilot

# Prepare all geometries at each workflow margin
make -C met1-met2-fringe prepare
make -C met1-met2-fringe limits
```

The pilot is the first training cross section at length `4 µm`. To begin solving, use `FasterCap`
`6.4.0` or later inside the existing process-tree resource guard. Verify a hard cgroup memory limit
of at most `5 GiB` and disabled swap for the whole process tree before launching. Keep the RSS
monitor and wall-clock deadline active during mesh export and solving. The generated Makefile checks
the cgroup limits and enforces serial jobs and one thread per solver. Save logs and checkpoints if a
run is stopped or fails.

```sh
# Run only after the guard has verified the limits above
kpex calibrate solve --manifest met1-met2-fringe-pilot/manifest.json \
  --solver fastercap --jobs 1 --threads-per-job 1 --solver-timeout-seconds 900 \
  --mesh-max-area-um2 16 --mesh-min-angle-deg 30 \
  --fastercap-mesh-refinement 0.0001953125 \
  --fastercap-gmres-tolerance 1e-8 --fastercap-interaction-ratio 0.5 \
  --out-dir met1-met2-fringe-pilot-coarse
```

Review pilot matrices, substrate couplings, panel counts, and resource use before proceeding. The
full generated run varies one declared control at a time:

- Initial maximum triangle area: `16`, `8`, and `4 µm²`
- GMRES tolerance: `1e-4`, `1e-6`, and `1e-8`
- Physical stack margin: `8`, `12`, and `16 µm`
- Manual mesh refinement stays fixed at `0.0001953125`

The [offline replay](pilot-report.md#offline-replay) checks all three series on the
pilot geometry, including the two substrate couplings in both directions. A new
reference margin requires a fresh mesh and GMRES study at that margin.

Run the full matrix only after the pilot supports proceeding and while the same guard remains active:

```sh
make -C met1-met2-fringe all
```

## Fit handoff and limitations

`make all` collects and qualifies the saved matrices before invoking `fit-fringe`. The fit reads the
fixed overlap row from each prepared technology snapshot. It checks that the solver, stack, scale
mode, controls, and table bindings agree. It produces a report for review. It does not update the
PDK table.

The directional fit depends on an accepted `met2`/`met1` overlap coefficient for the same nominal
stack and electrostatic problem. This specification binds the currently shipped `147.570 aF/µm²`
value as its fixed input. Do not treat fringe coefficients as candidates for use until the overlap
term has been qualified for the corresponding boundary conditions. An overlap result from a
different finite-domain boundary condition does not transfer automatically. If the accepted overlap
value changes, refit both fringe directions with that value and retain the evidence
for the exact overlap input. The
[dependent fit](../sky130-overlap/README.md#refitting-fringe-with-a-proposed-overlap)
can reuse the field solutions when the physical problem is unchanged.

Successful plan generation or preparation does not prove that `FasterCap` is installed, that any
native solve ran, that the matrix converged, or that the fit is acceptable. Numerical agreement with
a table or solver does not establish agreement with silicon measurements.

[sky130-parasitics-source]: https://docs.google.com/spreadsheets/d/1N9To-xTiA7FLfQ1SNzWKe-wMckFEXVE9WPkPPjYkaxE/edit?pli=1&gid=1654372372#gid=1654372372
