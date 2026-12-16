# Grounded directional fringe study for `met1` and `met2`

**Keep both nominal fringe coefficients.** All 160 `Palace` runs completed,
but only 13 of the 16 layouts stabilized. Qualification stopped the workflow
before fitting. Even the seven stabilized training layouts require at least
**104.321 aF** worst absolute error at the nominal overlap, against a
`10 aF` fit budget.

## Which checks failed?

The [geometry](README.md#geometry-and-fit) uses `A` for `met1` and `B` for
`met2`. Each layout has ten runs sharing a reference at order three,
`0.570 µm` target edge length, `1e-10` linear tolerance, `28 µm` physical
stack margin and `16 µm` of exterior padding. The outer boundary is grounded.
The three failed checks all involve mutual surface charge. In the table,
the arrow points from excitation to charge terminal. Dimensions are in µm.

| Case | Widths A / B | Offset | Length | Status | Check | Observed / allowed (aF) |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| `c0003` | 1.38 / 0.46 | −0.23 | 16 | `REJECTED` | Reciprocity at 0.6375 | 45.170 / 41.127 |
| `c0008` | 0.46 / 1.38 | +1.15 | 12 | `INCOMPLETE` | B ← A change from 0.6375 to 0.603 | 9.952 / 8.200 |
| `c0011` | 0.69 / 1.38 | −0.46 | 16 | `INCOMPLETE` | A ← B change from 0.6375 to 0.603 | 59.858 / 49.892 |

- The first mesh of `c0003` gave directed magnitudes of `2011.204` and `2056.374 aF`
- The two incomplete cases passed the last mesh step. Qualification requires two consecutive passes
- Every reference and final mesh step passed. Both substrate couplings passed in both directions, including the pair that failed in the [earlier `FasterCap` pilot](margin-28um.md)
- All layouts passed the solver tolerance, stack margin and exterior padding checks

The numerical allowance is the greater of `2 aF` and 2% of the applicable
magnitude. For a refinement change, the reference entry sets the relative
allowance. This criterion is separate from the fit budget.

## A lower bound independent of the two coefficients

Exclude the three non-stabilized layouts, the `12 µm` length holdouts and
the entire `−0.92 µm` offset holdout. For each of the three remaining
cross-sections subtract the nominal overlap contribution of
`147.570 aF/µm²` times overlap area from the field-energy coupling.
The [continuous fringe model](../../../kpex/calibration/fringe_fit.py)
then predicts `L (w₁ c₁ + w₂ c₂) + b`. The two directional coefficients
are shared. Each cross-section gets its own unrestricted end correction
`b`, which cancels on taking length differences.

| Offset (µm) | Lengths (µm) | Overlap width (µm) | w₁ | w₂ | Corrected difference (aF) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| −0.23 | 4 → 8 | 0.23 | 0.39017524 | 0.84023642 | 361.309797 |
| +1.15 | 4 → 16 | 0 | 0.10035627 | 0.05175070 | 421.430311 |
| −0.46 | 4 → 8 | 0.46 | 0.79682729 | 0.39017524 | 344.994176 |

Matching the two partial overlaps exactly would give a slope of
`11.056 aF/µm` across the gap. The measured slope is `35.119 aF/µm`.

Form the two columns `ΔL w₁` and `ΔL w₂`. Their cross product, normalized
to unit sum of absolute values, gives weights of approximately
`(−0.00871538, +0.72254849, −0.26873613)`. These cancel both model
terms. Applied to the measured differences they give `208.642484 aF`.
If every individual error is at most `E`, the absolute weighted sum
cannot exceed `2E`. Hence `E ≥ 104.321242 aF`.

The [test](../../../tests/calibration/grounded_fringe_test.py) solves for
alternating signed errors at each pair of endpoints and checks the seventh
sample, the `8 µm` length at positive offset. This attains the bound with
unrestricted coefficients. Physical constraints can only increase the
minimum. This diagnostic uses a fixed overlap, an `8 µm` normalized halo
and the recorded solver data. It establishes neither a qualified fit nor
accuracy against silicon.

## Offline replay

The [archive](evidence/palace-grounded-fringe/native.tar.xz) retains the
workflow, study, original qualification report, run manifests, native
energy, excitation and flux CSVs, collection records and resource receipts.
The runs used `KPEX 0.15.0`, `kpex-plugin-palace 0.5.0` and
`kpex-plugin-gmsh 0.4.0`. The bound runs without plugins. Install the
matching `Palace` plugin to check all 160 measurements and directed changes.

```sh
poetry run pytest tests/calibration/grounded_fringe_test.py
```
