# Directional fringe at a `28 µm` stack margin

**Both final margin changes pass, but the new reference fails reciprocity.**
For `w138_r046_oN023_l004` the `met2`–substrate charge difference
is `5.871 aF` against `4.636 aF` allowed. The
[qualification report](evidence/fastercap-pilot/margin-28um/qualification/qualification.pb.json)
records `REJECTED`. Keep the full fringe study on hold.

## Margin sensitivity

Extend the [previous margin series](requalification.md) at a fixed
`4 µm²` initial maximum triangle area, `30°` minimum angle, GMRES
tolerance `1e-8`, manual refinement `-m 0.0001171875` and interaction
ratio `-d 0.5`. The `met1` and `met2` wires and the open exterior
condition stay fixed. The substrate and dielectric extents change.

The [study](evidence/fastercap-pilot/margin-28um/study.pb.json) uses the
`28 µm` level to determine each allowance, the greater of `2 aF` and
`2%` of that entry's final magnitude. The last column gives the largest
absolute change relative to its own allowance across eight entries.

| Margin step (µm) | Limiting direction | Change (aF) | Allowance (aF) | Fraction |
| --- | --- | ---: | ---: | ---: |
| 16 → 20 | `B ← A` | 10.918 | 9.236 | 1.182 |
| 20 → 24 | `subs ← B` | 2.104 | 4.518 | 0.466 |
| 24 → 28 | `A ← B` | 6.652 | 9.187 | 0.724 |

These checks compare the same direction across two runs. Reciprocity
compares opposite directions within one run. Here `A` denotes `met1`
and `B` denotes `met2`. The charge conductor is on the left. Couplings
are the negative native off-diagonal entries in aF.

| Margin (µm) | `B ← subs` | `subs ← B` | Difference | Allowance |
| ---: | ---: | ---: | ---: | ---: |
| 24 | 229.771 | 227.558 | 2.213 | 4.595 |
| 28 | 231.780 | 225.909 | 5.871 | 4.636 |

The two directions move apart while remaining individually within
their margin allowances. Averaging the pair would conceal this failure.

## Separating interaction refinement from panel refinement

The [finer initial mesh](requalification.md#a-finer-initial-mesh)
at `24 µm` failed reciprocity even at `-m 0.0001171875`. To test the
effect of the interaction setting alone, keep all 34 original input
files at `2 µm²` initial area, start from `mesh-fine-24` and change
only the interaction ratio from `0.5` to `0.3`.

In the recorded `FasterCap` revision,
[`SolveCapacitance.cpp`](https://github.com/iic-jku/FasterCap/blob/171f2462fc33b1e67e8d02227c7d141fe95ee3ee/Solver/SolveCapacitance.cpp#L119-L124)
sets the interaction threshold to the product of `-m` and `-d`.
The [panel subdivision](https://github.com/iic-jku/FasterCap/blob/171f2462fc33b1e67e8d02227c7d141fe95ee3ee/Solver/Autorefine.cpp#L2676-L2681)
uses `-m`, while [interaction refinement](https://github.com/iic-jku/FasterCap/blob/171f2462fc33b1e67e8d02227c7d141fe95ee3ee/Solver/Autorefine.cpp#L3044-L3057)
also uses geometric criteria. The executable reports local source
changes. All three runs use the same binary digest.

| Run | `-m` | `-d` | Refined panels | Links | `B ← subs` (aF) | `subs ← B` (aF) | Difference (aF) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `mesh-fine-24` | 0.0001953125 | 0.5 | 50,874 | 113,141,354 | 230.125 | 219.247 | 10.878 |
| `ratio-3` | 0.0001953125 | 0.3 | 50,874 | 116,557,550 | 229.700 | 218.788 | 10.911 |
| `mesh-2` | 0.0001171875 | 0.5 | 77,176 | 188,322,120 | 229.617 | 218.354 | 11.264 |

The link counts include the self-potential of each panel. Changing
`-d` alone increased the count by 3,416,196 while the panel count
stayed fixed. Both directions fell by less than `0.46 aF`. The new
difference still exceeds the `4.594 aF` allowance.

The last two runs share the interaction threshold, but the finer
panel discretization changes the hierarchy as well. This comparison
does not isolate a single source of error. The interaction probe
is outside the formal margin study. It provides no basis for accepting
a directional fringe fit. The [charge-density replay](substrate-charge.md)
locates the change on the substrate faces at fixed `24 µm` margin.

## Reproduction

Use the [original execution environment](pilot-report.md#execution),
the [pilot geometry](pilot-patterns.pb.json) and the
[pilot commands](README.md#generate-and-prepare). Set `domain_margin_um`
in a copy of the pattern specification for each preparation. Use the
following options for the two new runs, with
`--fastercap-gmres-tolerance 1e-8 --mesh-min-angle-deg 30` in both.

| Run | Margin (µm) | `--mesh-max-area-um2` | `--fastercap-mesh-refinement` | `--fastercap-interaction-ratio` |
| --- | ---: | ---: | ---: | ---: |
| `margin-28` | 28 | 4 | 0.0001171875 | 0.5 |
| `ratio-3` | 24 | 2 | 0.0001953125 | 0.3 |

The [guard receipts](evidence/fastercap-pilot/margin-28um/resources)
record one solver thread, a `5 GiB` hard limit and disabled swap.
The two runs took `471 s` and `276 s` of the `900 s` per-run deadline.
The peak sampled working sets were `3933.2` and `2823.3 MiB`.

## Offline replay

Verify the [archive checksums](evidence/fastercap-pilot/SHA256SUMS)
and replay both checks from the repository root. The margin test
recomputes the qualification decision. The interaction test checks
the solver input hashes, controls and both directions independently.

```sh
(cd calibration/sky130A/nominal/magic-compatible/fringe/evidence/fastercap-pilot && shasum -a 256 -c SHA256SUMS)
poetry run pytest tests/calibration/fringe_example_test.py -k 'margin_steps or interaction_ratio'
```
