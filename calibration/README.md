# Capacitance calibration

Start with the [nominal `sky130A` decisions](sky130A/nominal/magic-compatible/README.md)
or the [workflow example](../examples/calibration/length/README.md).
The [row inventory](nominal-capacitance-coverage.md) describes the coverage
and missing physical bindings across technologies.

## How to compare models

Store studies under `calibration/<PDK>/<scenario>/<capacitance model>/`.
The first two components select the technology and physical assumptions.
The last identifies the formulas and coefficient meanings used for fitting
and production extraction. A model change does not by itself create a
different physical stack.

- Record the pattern specifications, roles, controls, qualification evidence, fit decisions and candidate together. Keep the report digest chain intact
- Give a different formula family its own directory beside the baseline, with its own fitting inputs, decisions, production predictions and review catalog
- Reuse a solver result by its verified source and digest when the resolved physical scene, electrical terminals, boundary, units and numerical controls still match. Preserve the holdout role for a fair comparison
- A changed physical scene or measurement needs new evidence. A changed fitting formula needs a new fit. Keep earlier results available for direct comparison

Full solver working directories stay outside Git. The repository retains
compact evidence and [instructions for verified local replay](sky130A/nominal/magic-compatible/replay.md).
The directory structure organizes studies. The calibration commands take
explicit input paths and do not infer a model or a PDK from these names.

## Starting a new PDK

`MAGIC` support is optional. The field solvers measure capacitances from
a resolved physical scene. A `MAGIC` comparison, where available, checks
compatibility with one extraction model. It supplies no required training data.

Today `kpex calibrate` can [generate a Makefile](../examples/calibration/length/README.md)
from a specification, prepare cases, execute and collect solver runs,
qualify measurements, fit coefficients and export a candidate against
an existing technology catalog. The [binding checks](../kpex/calibration/coefficient_bindings.py)
require explicit layer-to-profile mappings and exactly one existing table
row per target. The [workflow specification](../protos/kpex/calibration/workflow.proto)
also supplies the geometries, roles, refinement settings and acceptance
criteria. A bare stack does not yet generate these inputs.

A future unattended flow needs a one-time technology description and a
model-specific study policy. The following capabilities are design goals.

1. Resolve conductor and dielectric geometry, material properties, the substrate reference, units and electrical layer identities. Bind layout layers to physical profiles and flag missing or ambiguous bindings
2. Enumerate supported targets for the selected model, including both directions of each applicable fringe pair. Represent missing coefficients explicitly so an uncalibrated row cannot be mistaken for a measured zero
3. Use legal widths, spacings, geometry ranges and stack distances to generate informative training cases and independent holdouts. Declare numerical and prediction budgets before solving
4. Schedule guarded refinements and retain reusable evidence. Fit dependencies in order, including the selected overlap before the two fringe directions
5. Verify the candidate in production on the holdouts. Report accepted, rejected and unsupported rows with their evidence. Where no shipped value exists, leave a rejected row unresolved and report incomplete coverage

This would allow automatic generation of a candidate and its coverage
report for a new PDK. A complete table still depends on the available
physical inputs and the ability of the selected model to express the
measured behavior. Promotion to maintained PDK data remains a review
decision.
