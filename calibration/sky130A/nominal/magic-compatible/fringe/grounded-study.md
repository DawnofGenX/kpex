# Grounded directional fringe study for `met1` and `met2`

**Keep both nominal fringe coefficients.** All 16 layouts stabilized
in the [revised study](#common-reference-workflow) at `0.540 µm`.
The minimum possible worst training error is **127.191 aF** with nominal
overlap and **126.928 aF** with refitted overlap. The budget is `10 aF`.

## Which checks failed?

All 160 measurements of the initial `Palace` study completed. Only 13 of
16 layouts stabilized, so qualification stopped that study before fitting.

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

## Finer mesh checks

Each of the three layouts passes two overlapping mesh sequences.
Both track field energy and surface charge, including both directions
of each substrate coupling. Each percentage is the largest absolute
step change divided by its allowance over both steps and all tracked
entries. The last columns give the mutual charge reciprocity check at
`0.510 µm` and the change in field-energy coupling from `0.570` to
`0.510 µm`.

| Case | 0.603 → 0.570 → 0.540 µm | 0.570 → 0.540 → 0.510 µm | Defect / allowance (aF) | Coupling change (aF) |
| --- | ---: | ---: | ---: | ---: |
| `c0003` | 44.6% | 44.7% | 13.740 / 40.071 | −20.471 |
| `c0008` | 14.1% | 14.8% | 4.682 / 8.276 | −1.848 |
| `c0011` | 22.4% | 19.9% | 20.489 / 50.135 | −6.829 |

For `c0003` the cumulative change is about 1.02% of the original coupling.
Its magnitude of `20.471 aF` exceeds the `10 aF` fit budget. The original qualification remains
**13 of 16**. Its other axes were measured at `0.570 µm`. Substituting
three finer references would mix mesh settings across the fit.

## A lower bound independent of the two coefficients

For the initial study, exclude the three non-stabilized layouts, the `12 µm` length holdouts and
the entire `−0.92 µm` offset holdout. For each of the three remaining
cross-sections subtract the nominal overlap contribution of
`147.570 aF/µm²` times overlap area from the field-energy coupling.
The [continuous fringe model](../../../../../kpex/calibration/fringe_fit.py)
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

The [test](../../../../../tests/calibration/grounded_fringe_test.py) solves for
alternating signed errors at each pair of endpoints and checks the seventh
sample, the `8 µm` length at positive offset. This attains the bound with
unrestricted coefficients. Physical constraints can only increase the
minimum. This diagnostic uses a fixed overlap, an `8 µm` normalized halo
and the recorded solver data. It establishes neither a qualified fit nor
accuracy against silicon.

## Common reference workflow

The second study kept the geometry, holdouts, grounded boundary and
budgets fixed. It used the coarsest successful three-mesh sequence,
`0.603 → 0.570 → 0.540 µm`. The `0.510 µm` runs remain diagnostic.

The four-level exterior padding plan stopped at **159 of 160** verified
measurements, including 35 imports from the previous mesh studies.
The initial export and one isolated retry of `c0012-r07` both reported
`Could not recover boundary mesh: error 2` before `Palace` started.
This is the `12 µm` length holdout at offset `−0.46 µm` with `10 µm`
exterior padding. Neither attempt produced a measurement.

We defined two checks after that failure. Both required every layout
to stabilize, including both directions of both substrate couplings.

| Check | Exterior padding in µm | Measurements | Stabilized |
| --- | --- | ---: | ---: |
| All available data | 6 → 10 → 13 → 16, omitting 10 only for the failed layout | 159 | 16/16 |
| [Common settings for fitting](workflow-palace.pb.json) | 6 → 13 → 16 on every layout | 144 | 16/16 |

The fit needs two preceding settings shared by every layout to measure
sensitivity. Removing the intermediate level for all layouts creates a
longer first step. The largest changes used `76.16%` of the entry budget
from `6 → 13 µm` and `18.99%` from `13 → 16 µm`. The other axes used
the same `0.540 µm` reference and passed both successive changes.

| Axis | Coarse → intermediate → reference | Largest fraction of allowance |
| --- | --- | ---: |
| Target mesh edge length (µm) | 0.603 → 0.570 → 0.540 | 71.42% |
| Linear solver tolerance | 1e-6 → 1e-8 → 1e-10 | 0.10% |
| Physical stack margin (µm) | 21 → 25 → 28 | 78.37% |
| Exterior padding (µm) | 6 → 13 → 16 | 76.16% |

## Rejected fits

Each fit uses the same nine training layouts. Seven holdouts cover the
`12 µm` lengths and the entire `−0.92 µm` offset, counting the intersection
once. Each cross section has its own end correction. The held-out
offset uses its own length series to estimate that correction. Only
the training cross sections determine the two directional coefficients.

The [refit](../overlap/README.md#refitting-fringe-with-a-proposed-overlap)
uses the accepted overlap report for both area subtraction and fringe
integration. Coefficients below are in aF/µm, with maximum absolute
residuals in aF.

| Fixed overlap (aF/µm²) | `met1` → `met2` | `met2` → `met1` | Training | Holdout | Decision |
| ---: | ---: | ---: | ---: | ---: | --- |
| 147.570000 | 77.218435 | 71.948744 | 377.396 | 281.986 | Rejected |
| 147.299855 | 77.432512 | 71.998825 | 376.698 | 281.463 | Rejected |

The largest errors occur across the `1.15 µm` gap at lengths `16 µm`
and `12 µm`. The measured slope is `35.042 aF/µm`. The two fits predict
`11.473` and `11.516 aF/µm`. The [production comparisons](../combined-review/README.md#production-holdouts)
use the retained rows and omit the fitted end corrections.

## Minimum error on the nine training cases

Apply the [same bound](#a-lower-bound-independent-of-the-two-coefficients)
to the `4 → 16 µm` differences at all three training cross sections.
Solving for the six signed endpoint errors attains the bound. The three
interior lengths at `8 µm` also lie within it. The two positive coefficients
attaining the reference minimum are `90.924680` and `90.732118 aF/µm`
at nominal overlap, or `91.116024` and `90.753793 aF/µm` after refitting
overlap. These minimize the maximum error, a different objective from
the slope fit above.

Each table entry is a separate minimum in aF at the indicated setting.
All nine training observations exist even at `10 µm` padding because the
missing layout is a holdout. That row is diagnostic only.

| Setting | Nominal overlap | Refitted overlap |
| --- | ---: | ---: |
| Reference | 127.191114 | 126.928002 |
| Mesh 0.603 µm | 127.218817 | 126.954958 |
| Mesh 0.570 µm | 127.631190 | 127.367456 |
| Linear tolerance 1e-6 | 127.191113 | 126.928001 |
| Linear tolerance 1e-8 | 127.191114 | 126.928002 |
| Stack margin 21 µm | 127.221932 | 126.958719 |
| Stack margin 25 µm | 127.395170 | 127.132015 |
| Exterior padding 6 µm | 127.121081 | 126.858000 |
| Exterior padding 10 µm | 127.147385 | 126.884291 |
| Exterior padding 13 µm | 127.162815 | 126.899708 |

The earlier `104.321 aF` bound used only seven training cases. The new
set adds two `16 µm` layouts. Comparing the same nine at `0.570` and
`0.540 µm` changes the nominal minimum by only `0.440 aF`.

## Offline replay

The compact archives cover the [initial study](evidence/palace-grounded-fringe/native.tar.xz),
[six finer runs](evidence/palace-mesh-refinement/native.tar.xz) and
[common reference](evidence/palace-common-reference/native.tar.xz). The
last includes the original 160-task plan, both failure records, the 159
native measurements, both qualification reports and both rejected fits.
The runs used `KPEX 0.15.0`, `kpex-plugin-palace 0.5.0` and
`kpex-plugin-gmsh 0.4.0`. The tests recompute the bounds and fits from
energy CSVs. Install the matching `Palace` plugin for the directed matrix
and refinement checks.

```sh
poetry run pytest tests/calibration/grounded_fringe_test.py
```

The [combined replay](../combined-review/README.md#rebuild-both-candidates-from-complete-collections)
uses the original task IDs and complete collections. The full fringe
return is local and unpublished. Its SHA-256 is
`24a81f2abedea9f8d9acd3fe8d8f2dd163d50f108be9be893ed39a67cc6b9d25`.

## Preparing a fresh run

Inspect the revised plan with the `Palace` and `Gmsh` plugins installed.

```sh
kpex calibrate makefile \
  --specification calibration/sky130A/nominal/magic-compatible/fringe/workflow-palace.pb.json \
  --out-dir grounded-fringe
make -C grounded-fringe help
```

The generated Makefile schedules nine settings for 16 layouts, or
**144 measurements** from a fresh directory. Omitting `exterior-10`
renumbers later runs in the batch plan. Receipts bind
the original workflow and task paths, so the new plan cannot resume
the earlier batch. Use the resource guard with an `8 GiB` hard limit
per worker and one thread.
