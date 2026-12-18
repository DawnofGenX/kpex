# SKY130 `met1`–substrate calibration

This study for [#684](https://github.com/iic-jku/kpex/issues/684) fits the nominal
`sky130A` substrate area and perimeter coefficients from one rectangular `met1`
conductor above the explicit `subs` reference. There is no `met2` plate or other
shielding conductor.

**Retain the shipped `26.009 aF/µm²` and `36.253 aF/µm`.** The
[grounded study](grounded-rectangle-study.md) qualified all eight narrow
and all eight wide plates. Both fits were `REJECTED` at the `10 aF` residual
budget. The [surface-placement study](surface-probes.md) gives the
minimum error achievable by any choice of coefficients.
[Extending the physical stack margin](stack-margins.md) raises that
minimum to `11.938 aF` for narrow plates at `64 µm` and `16.624 aF` for
wide plates at `128 µm`. The wide training plates alone rule out the target.

The [earlier study](study-report.md) used an [archived workflow](evidence/palace-eight-rectangles/workflow.pb.json)
with 64 solves and zero normal flux at the outer boundary. Its eight cases
also stabilized and the fit was rejected. Keep these measurements separate from the grounded studies.

## Run the workflow

The earlier zero-flux run used `kpex 0.14.0`, `kpex-plugin-palace 0.4.1` and `kpex-plugin-gmsh 0.3.1`.
For the current workflow, use core and plugin versions that support separate physical
extent and exterior padding, as described in the [Palace setup](../overlap/README.md#generate-repeatable-runs).
The workflow explicitly selects the tested fixed-mesh error-estimator tolerance of
`0.01` and keeps the separate linear-solver tolerance fixed for mesh refinement.

**Hold the eight-rectangle run at the original settings.**
The [grounded `6 × 8 µm` pilot](grounded-pilot.md)
reached the process-tree memory stop at the requested `0.3 µm` edge size.
The pilot passes at `0.45 µm`, but the largest training plate reaches
the same memory limit at that setting.
The [paired study](mesh-endpoints.md) qualified both plates at order three
with a `0.525 µm` reference. The [completed study](grounded-rectangle-study.md#numerical-qualification)
uses these settings for all eight narrow plates. Its archived workflows
include the actual mesh controls for both ranges.

Generate the requested workflow and check the resource limits first.

```sh
kpex calibrate makefile \
  --specification calibration/sky130A/nominal/magic-compatible/substrate/workflow-palace.pb.json \
  --out-dir met1-substrate-palace

make -C met1-substrate-palace limits
```

`make -C met1-substrate-palace all` runs the full study at the settings
in the supplied specification, including the `0.3 µm` reference.
If `fit-substrate` rejects a fit, it writes its report and exits with a nonzero
status. `make all` stops at that stage and leaves the results available for inspection.

Run inside a container with a verified total **5 GiB hard memory limit**, swap
disabled, and the existing process-tree resource guard. The generated Makefile
requires memory containment and runs one job with one thread at a time.
The recorded runs reached the total-memory cap in six cases without an OOM; see
the [resource summary](study-report.md#resource-use). Individual
stage targets allow inspection and resuming completed work without copying commands.
The formal workflow requires **88 solves** across eight rectangles and eleven settings
per rectangle. The refinement axes share one reference setting. The two
surface-placement probes per rectangle are additional diagnostics.

## Wide-plate study

**Hold the wide-plate sweep at the original settings.**
On the smallest rectangle the
[order-two pilot](wide-pilot.md#numerical-qualification) passed all four
numerical checks at a target edge size of `0.375 µm`. The largest
square [hit the memory guard](wide-pilot.md#largest-training-plate) at
that setting. The [paired study](mesh-endpoints.md) qualified both
plates at order two with a `0.45 µm` reference. The formal workflow
still specifies order three.

The [wide-plate workflow](workflow-wide-palace.pb.json) repeats the same
eleven settings on eight larger rectangles. Keep its fit separate from the
narrow rectangles. The [earlier study](study-report.md#model-and-applicability)
found an area coefficient above the physical upper bound for the nominal stack.
Here both dimensions are at least `16 µm`, or `10.84` times the
`1.4761 µm` separation between `met1` and the substrate.

| Role | Width × length (µm) |
| --- | --- |
| Training | 16 × 16, 16 × 32, 16 × 36, 24 × 24, 16 × 48, 36 × 36 |
| Validation | 20 × 28, 28 × 32 |

The `16 × 32` and `24 × 24 µm` plates both have a `96 µm` perimeter.
Their area difference of `64 µm²` isolates the area term in the fitted
model. The `16 × 36` and `24 × 24 µm` plates both have area `576 µm²`.
Their perimeter difference of `8 µm` isolates the perimeter term.
The full training design has rank three and a column-normalized condition
number of `26.23`. With each training coupling perturbed independently by
up to `10 aF`, the maximum changes in the least-squares coefficients are
`0.0778 aF/µm²` for area and `0.9811 aF/µm` for perimeter. These are
design sensitivities calculated before solving.

Generate the workflow and prepare only the smallest wide plate first.

```sh
kpex calibrate makefile \
  --specification calibration/sky130A/nominal/magic-compatible/substrate/workflow-wide-palace.pb.json \
  --out-dir met1-substrate-wide
kpex calibrate prepare --pdk sky130A \
  --patterns calibration/sky130A/nominal/magic-compatible/substrate/wide-pilot-patterns.pb.json \
  --out-dir wide-pilot
```

With the same process-tree guard, memory and swap limits as above, check
`make -C met1-substrate-wide limits` and run the coarse pilot.

```sh
kpex calibrate solve --manifest wide-pilot/manifest.json \
  --solver palace --solver-options met1-substrate-wide/options/mesh-coarse.pb.json \
  --jobs 1 --threads-per-job 1 --solver-timeout-seconds 900 \
  --out-dir wide-pilot-coarse
```

The [completed wide study](grounded-rectangle-study.md#fit-error-across-all-settings)
uses the order-two controls on all eight rectangles. The two independent
surface placements add 16 diagnostic solves per range. Keep the two
exports separate because both fits target the same row.

## What is fitted

The six narrow training rectangles are `2 × 4`, `2 × 10`, `4 × 4`, `4 × 10`, `6 × 8` and
`6 × 12 µm`. The `3 × 9` and `5 × 6 µm` rectangles are held out. Their values do not
enter the fit or select its weights.

`fit-substrate` fits

```text
C(W, L) = c_A W L + c_P 2(W + L) + C_0
```

Both `c_A` and `c_P` map to the substrate table row. `C_0` is a signed finite-pattern
constant offset and must not be written to that row. Independently varying width
and length distinguishes all three terms algebraically, but does not isolate
their physical contributions. The narrow area estimate exceeds the nominal
stack's conservative parallel-plate bound of **28.31 aF/µm²**. See the [physical check and wide-plate
follow-up](study-report.md#physical-area-capacitance-check). The fitted quantity is the explicit
native conductor–substrate coupling, not a retained diagonal that could also
contain capacitance to the exterior boundary.

Numerical qualification uses `max(2 aF, 2% × |reference entry|)`. The separate fit
budget is **10 aF**, checked against training residuals, holdouts and numerical
refits. Parameter sensitivity must also resolve both table coefficients. These
checks assess this electrostatic model over the stated dimensions; they do not
establish agreement with silicon measurements or qualify another layer or corner.

## Numerical controls and surface probes

The archived fit used zero normal flux on the outer boundary.
The supplied grounded workflows require separate physical stack and
exterior padding studies and a typed domain receipt. The table below
describes their original settings. The [paired studies](mesh-endpoints.md#controls)
use different mesh scales and reduce the polynomial order for wide plates.

The reference uses a `24 µm` domain margin, polynomial order `3`, base edge/maximum
mesh lengths of `0.3 / 3 µm`, mesh scale `1` and linear-solver tolerance `1e-10`.
The four required refinement axes change one control at a time:

| Axis | Settings | Other controls |
| :--- | :--- | :--- |
| Initial mesh size | Scales `2`, `1.5`, `1` | Reference domain and solver tolerance |
| Linear-solver tolerance | `1e-6`, `1e-8`, `1e-10` | Reference domain and mesh |
| Physical stack extent | Domain margins `8`, `12`, `16`, `24 µm` | Reference mesh, solver tolerance and `16 µm` exterior padding |
| Numerical exterior | Padding `4`, `8`, `12`, `16 µm` | Reference mesh, solver tolerance and `24 µm` physical domain margin |

The outer boundary is grounded. The numerical exterior between that boundary
and the physical stack contains background material. Primary capacitance comes
from field energy. Independent directed charge measurements use a closed
dielectric surface around `A`, with lateral, below and above clearances of
`0.5 µm`. Substrate charge is integrated on a surface `0.2 µm` outside it on all sides.

The supplied [`surface-nearer.pb.json`](surface-nearer.pb.json) and
[`surface-farther.pb.json`](surface-farther.pb.json) multiply all three clearances
around `A` by `0.75` and `1.25` and keep the substrate clearance fixed.
Remeshing can shift both energy and surface-charge measurements even
when the conductors stay fixed. These commands use the original `0.3 µm`
reference. For a different reference, match `mesh_scale` and
`polynomial_order` in copies of the probe files and use the corresponding
prepared manifest. Run under the same resource guard from the repository root.

```sh
for placement in surface-nearer surface-farther; do
  kpex calibrate solve \
    --manifest met1-substrate-palace/output/baseline/prepared/mesh-coarse/manifest.json \
    --solver palace \
    --solver-options "calibration/sky130A/nominal/magic-compatible/substrate/$placement.pb.json" \
    --jobs 1 --threads-per-job 1 --solver-timeout-seconds 900 \
    --out-dir "met1-substrate-palace/output/probes/$placement"
done
```

The reference and the first named mesh run share the `24 µm` preparation.
The probe options select the reference mesh size.

The [32 placement probes](surface-probes.md) use the paired studies'
mesh settings. At both probe clearances and at the reference, the
[lower bound on the worst absolute residual](surface-probes.md#lower-bound-on-the-worst-absolute-residual)
exceeds `10 aF` for the narrow plates including holdouts and for the wide
training set alone. These diagnostics stay outside formal qualification.

## Export a substrate decision for review

Use the complete saved artifacts from a qualified study and a completed
`fit-substrate` report. The compact archive in this example supports numerical
fit replay from the native CSVs. Export requires its complete study archive.

Create a `CalibrationCandidateSpecification` with the substrate fit, study
and qualification report paths. For a substrate-only review, include just
the `substrate_fit_path` input from the [candidate example](../overlap/README.md#export-a-candidate-for-review).

```sh
kpex calibrate export-candidate \
  --base-catalog /path/to/nominal/catalog.pb.json \
  --specification candidate-specification.pb.json \
  --out-dir substrate-review
```

The exporter replays qualification and fitting without launching a solver.
An accepted fit supplies the area and perimeter coefficients for the bound
substrate row. A completed fit that is rejected on replay retains both
nominal values and records the reasons. The finite-pattern offset stays in
the fit report.

The standalone `substrate-review/review/catalog.pb.json` keeps the original
default and adds an opt-in `calibration-candidate` scenario. The
`candidate.pb.json` report records each fit decision, base and candidate row
values in aF/µm² and aF/µm, and the evidence digests. Both decisions write a
review bundle. Use the report's decision before extracting with the review
scenario.

For each validation rectangle, `holdout_comparisons` records both directions
of the plate–substrate coupling from the primary solver matrix alongside the
nominal and final assembled `KPEX/2.5D` predictions. The extractor uses the drawn
rectangle, study grid, fringe scale mode and technology side halo. It omits
the finite-pattern offset. Check the extraction residuals independently of
the fit decision, including for a retained row. See the [comparison
conventions](../overlap/README.md#comparing-held-out-layouts) for
signs, resolution and numerical sensitivity.
