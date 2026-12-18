# Nominal `sky130A` capacitance results for the `MAGIC`-compatible model

**Keep the shipped coefficients.** All four study families stabilized
numerically. Only the overlap fit passed the `10 aF` fit budget. Applying
that area coefficient alone increased the worst mutual error on both
the aligned plates and the fringe holdouts.

This [first calibration study](https://github.com/iic-jku/kpex/issues/517)
covers five of the [211 table rows](../../../nominal-capacitance-coverage.md).
It compares extraction against 3D calculations for the sampled geometries.
It establishes neither full PDK coverage nor agreement with silicon.

[Reproduce the studies](replay.md) · [Inspect both candidate catalogs](combined-review/README.md#inspect-without-solver-archives) · [Compare production predictions](combined-review/README.md#production-holdouts)

## Fit decisions

The values in the error columns are the largest absolute residuals in
**aF** at the reference settings. Each fit has a **10 aF** budget.
Numerical qualification separately checks the matrices and two successive
changes per refinement axis, with an entry allowance of the greater of
`2 aF` and `2%` of the reference magnitude. Stabilization alone does not
bound systematic solver error.

| Target and study | Stabilized | Training | Holdout | Fit | What limits the result |
| --- | ---: | ---: | ---: | --- | --- |
| [Overlap, `met2` above `met1`](overlap/grounded-rectangle-study.md) | 8/8 | 1.435 | 0.725 | Accepted | Area, perimeter and constant fit these plates well. Only area transfers to the table |
| [Sidewall, `met1`](sidewall/full-study.md) | 16/16 | 3.845 | 12.341 | Rejected | At the withheld `0.56 µm` gap, the slope error alone accumulates to `12.322 aF` at `16 µm` length |
| [Substrate, narrow `met1` plates](substrate/grounded-rectangle-study.md) | 8/8 | 9.732 | 13.704 | Rejected | The `5 × 6 µm` holdout fails. The inferred area term exceeds the stack-based upper bound |
| [Substrate, wide `met1` plates](substrate/grounded-rectangle-study.md) | 8/8 | 16.016 | 16.015 | Rejected | A more plausible area term still misses the `24 × 24 µm` training plate and both holdouts |
| [Both fringe directions, nominal overlap](fringe/grounded-study.md#rejected-fits) | 16/16 | 377.396 | 281.986 | Rejected | At the `1.15 µm` gap, the fitted slope is `11.473 aF/µm` against `35.042 aF/µm` from the solver |
| [Both fringe directions, refitted overlap](fringe/grounded-study.md#rejected-fits) | 16/16 | 376.698 | 281.463 | Rejected | Recomputing both weights and area subtraction with the accepted overlap barely changes the discrepancy |

The two substrate ranges test the same row. The two fringe fits use
the same nine training layouts and seven holdouts. The original finer
fringe batch stopped at `159/160` when one mesh export failed twice.
The [revised study](fringe/grounded-study.md#common-reference-workflow)
uses 144 measurements with common padding levels. A separate diagnostic
also checked the 15 remaining measurements. No failed point was filled in.

## What changing the coefficients can fix

- **Overlap.** The fit proposes `147.299855` instead of `147.570 aF/µm²`. Moving the integration surfaces outward changes the estimate by `+0.743 aF/µm²`, more than the proposed adjustment. The aligned plates have coincident edges. Production predicts mutual coupling from area alone and lacks the fitted perimeter and end terms
- **Sidewall.** The reciprocal gap formula fits the sampled training gaps. The distributed slope overpredicts coupling at the held-out gap even before the end correction. These measurements do not identify a unique cause or rule out every coefficient pair
- **Substrate.** Even allowing a free constant alongside area and perimeter, the [minimum worst errors](substrate/surface-probes.md#lower-bound-on-the-worst-absolute-residual) across all eight rectangles are `11.185` and `11.397 aF` at the two reference settings. [Larger stack margins](substrate/stack-margins.md) raise those minima to `11.938` and `16.624 aF` at `64` and `128 µm`, respectively. These are finite-domain results
- **Directional fringe.** The [minimum worst training errors](fringe/grounded-study.md#minimum-error-on-the-nine-training-cases) are `127.191` and `126.928 aF`. Even freely adjusting one end correction per cross section cannot reconcile all three length slopes with two shared directional coefficients at either fixed overlap

The last two bounds hold for the recorded numerical fields and these
formulas. Changing the fitting weights cannot close those gaps. They
do not establish which replacement formula would work.

## What the production extractor sees

The [combined replay](combined-review/README.md) exports narrow and wide
substrate evidence separately. Each checks 18 holdouts and 100 directed
comparisons using the same `8 µm` halo and normalized scaling in the base
and candidate. Both produce the same opt-in table. Only the overlap row
changes. Rejected rows keep their shipped values.

| Largest absolute production error (aF) | Shipped | Candidate |
| --- | ---: | ---: |
| Aligned plates | 638.760 | 646.054 |
| Sidewall | 197.045 | 197.045 |
| Substrate, narrow / wide | 320.943 / 1464.712 | 320.943 / 1464.712 |
| Fringe layouts | 486.272 | 488.167 |

The production formulas omit the study-specific end corrections. Overlap
also changes the weights in the fringe integral, even across a gap. The
`10 aF` fit criterion is not an uncertainty guarantee on these predictions.

The [displacement check](combined-review/displacement.md) exposes a separate
limitation. Translating a `3 µm` plate by `200 nm` increases predicted mutual
coupling by about `62.6 aF` while both numerical references give a decrease.
The matched-coefficient `MAGIC` check with `--scale false` tests compatibility
separately. The directory name identifies the formula family. It does not
imply that normalized extraction duplicates `MAGIC` in every setting.

[Independent verification](https://github.com/iic-jku/kpex/issues/747)
should compare both substrate branches and mutual coupling before any
promotion. A [signed-overhang model](https://github.com/iic-jku/kpex/issues/736)
would need separate fits and production checks against the same physical
references wherever their geometry and solver assumptions still apply.
