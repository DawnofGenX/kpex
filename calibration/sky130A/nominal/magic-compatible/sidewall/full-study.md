# Full `met1` sidewall study

All 16 geometries **stabilized numerically**. The existing sidewall model
**failed the 10 aF fit budget** at the withheld gap. Retain the shipped
`met1` row. This is a comparison to a numerical solver for the sampled
geometries on nominal `sky130A`. It establishes no accuracy against silicon.

[Workflow](workflow-fastercap.pb.json) · [Study](evidence/fastercap-full-study/study.pb.json) ·
[Qualification](evidence/fastercap-full-study/qualification/qualification.pb.json) ·
[Fit](evidence/fastercap-full-study/fit/fit-sidewall.pb.json)

## Where the prediction missed

Two `1 µm` wide wires share a length of `4`, `8`, `12` or `16 µm`.
At each gap, the lengths `4`, `8` and `16 µm` determine the slope and end
correction of the coupling magnitude `−C[A ← B]` versus length. The
`12 µm` measurements test this length dependence. The entire `0.56 µm`
series is withheld from the fit of `K / max(g + offset, g / 2)`.

| Gap (µm) | Measured slope (aF/µm) | Predicted slope (aF/µm) | End correction (aF) | Slope error × 16 µm (aF) |
| ---: | ---: | ---: | ---: | ---: |
| 0.28 | 93.0480 | 93.0763 | +7.1298 | +0.4531 |
| **0.56** | **59.8447** | **60.6148** | **+0.0413** | **+12.3216** |
| 0.84 | 45.1435 | 44.9410 | −5.1081 | −3.2392 |
| 1.68 | 25.0530 | 25.3084 | −10.7197 | +4.0856 |

The diagnostic full-pair numerator is `48.663900 aF` and the signed offset
is `+0.242839 µm`. The fitted coupling stays positive and decreases with
gap. The condition number is `7.22` and neither parameter triggered the
sensitivity check. The end corrections belong to the separate length
fits. They do not map to the table.

These are finite-length residuals in aF, prediction minus solver, including
the local end correction. Bold cells are the seven distinct holdouts.
The largest absolute training residual was `3.84453 aF`.

| Gap (µm) | 4 µm | 8 µm | 12 µm | 16 µm |
| ---: | ---: | ---: | ---: | ---: |
| 0.28 | +1.00015 | −1.10376 | **+1.53888** | +0.89654 |
| 0.56 | **+3.11887** | **+6.10308** | **+9.70612** | **+12.34082** |
| 0.84 | −1.40718 | −0.72353 | **−1.03645** | −3.53789 |
| 1.68 | +0.53926 | +2.76601 | **+2.99981** | +3.84453 |

At `0.56 µm` and `16 µm` the fit predicts `969.87770 aF` against
`957.53688 aF`. The independent slope check already exceeds budget before
the end correction enters the prediction. Both failures concern the same
gap. This evidence does not isolate a unique physical cause.

## Qualification and sensitivity

The [seven runs](README.md#numerical-experiment) used a shared reference
with `4 µm²` initial maximum area, `1e-8` GMRES tolerance and `32 µm`
physical stack margin. Each step changes one control. The allowance for
each tracked entry is the greater of `2 aF` and `2%` of its reference
magnitude. The percentages below are the largest absolute changes as a
fraction of that allowance across all 16 cases and eight entries per case.

| Control | Levels | First step | Second step |
| --- | --- | ---: | ---: |
| Initial mesh area (µm²) | 16 → 8 → 4 | 52.68% | 61.13% |
| GMRES tolerance | 1e-4 → 1e-6 → 1e-8 | 0.358% | 0.00396% |
| Stack margin (µm) | 24 → 28 → 32 | 78.48% | 62.73% |

All 768 changes passed, including both directions of `A`–`B`, `A`–`subs`
and `B`–`subs`, and the two grounded wire diagonals. The native substrate
diagonal changes with the extent of the substrate and is outside this set.
All matrix and reciprocity checks passed. No tracked entry was unresolved.

Refitting at both alternate GMRES tolerances and both coarser meshes
reproduced the excess distributed-coupling error at `0.56 µm`
(`12.18–13.61 aF`). It was `10.12 aF` at the `28 µm` margin. At
`24 µm` even the length fits at `0.28` and `0.56 µm` failed their
holdout checks. The report retains each rejected refit's diagnostics.
Qualification of the entries does not bound the systematic error of the
model or the solver.

## Offline replay

From the repository root, restore the original inputs, native numerical
reports, logs and checkpoints. The archives group complete collections
by control. The shared reference is in `solver.tar.xz`.

For the CLI commands below, first [verify the full local archives](../replay.md#full-replay-with-local-archives).
The [compact replay tests](../replay.md#check-the-compact-evidence) work with the checkout alone.

```sh
evidence="$PWD/calibration/sky130A/nominal/magic-compatible/sidewall/evidence/fastercap-full-study"
(cd "$evidence" && shasum -a 256 -c SHA256SUMS)
replay=$(mktemp -d)
for bundle in mesh solver domain
do
  tar -xJf "$KPEX_CALIBRATION_ARCHIVES/sky130-sidewall--fastercap-full-study--$bundle.tar.xz" -C "$replay"
done
cp "$evidence/study.pb.json" "$replay/"
kpex calibrate qualify --study "$replay/study.pb.json" --out-dir "$replay/qualification"
kpex calibrate fit-sidewall --study "$replay/study.pb.json" \
  --qualification "$replay/qualification/qualification.pb.json" \
  --validation-gaps-um 0.56 --residual-budget-f 1e-17 --out-dir "$replay/fit"
```

Qualification returns `0`. The fit writes `fit/fit-sidewall.pb.json`
with status `REJECTED` and returns `1`. The generated `make` target
therefore exits with status `2`. To repeat collection before qualification,
run the following for each run ID in the study, for example `reference`.

```sh
run=reference
kpex calibrate collect --manifest "$replay/collected/$run/runs/manifest.json" \
  --out-dir "$replay/recollected-$run"
cmp "$replay/collected/$run/collection.pb.json" "$replay/recollected-$run/collection.pb.json"
```

On the original Linux environment all seven collections, the qualification
report and the fit replayed byte for byte. Eigenvalue roundoff can differ
between platforms. The offline test verifies the saved qualification
against the original solver evidence before repeating the fit.

## Production comparison

The [candidate exporter](../overlap/README.md#export-a-candidate-for-review) at
`690710a7` recorded `RETAIN_BASE_COEFFICIENTS` for the full-pair numerator
`45.56 aF` and offset `+0.268 µm`. The resolved candidate technology matched
the shipped technology. All 42 directed production predictions and residuals
were unchanged across the seven holdouts, using the same `8 µm` side halo
and `HALO_NORMALIZED` scaling.

At the failing geometry, both production extractions gave `880.38647 aF`
for `A ← B`, a residual of `−77.15041 aF`. The largest observed refinement
change for this entry was `2.75586 aF`. Across all seven holdouts, production
residuals ranged from `−124.84` to `−9.03 aF` for the two wire directions
and from `−197.04` to `−105.08 aF` for the four substrate directions.
These compare the retained table with the solver. The fit budget above
applies to the fitted model including the local end correction.

With the exporter and generated nominal catalog available, continue in the
same shell using a `CalibrationCandidateSpecification` next to the study.

```sh
cat > "$replay/candidate-specification.pb.json" <<'JSON'
{
  "schema_version": 1,
  "fits": [{
    "study_path": "study.pb.json",
    "qualification_path": "qualification/qualification.pb.json",
    "sidewall_fit_path": "fit/fit-sidewall.pb.json"
  }]
}
JSON
kpex calibrate export-candidate --specification "$replay/candidate-specification.pb.json" \
  --base-catalog "$PWD/kpex_protobuf/tech/sky130A/catalog.pb.json" --out-dir "$replay/production"
```

## Execution record

The [workflow](README.md#run-the-length-and-gap-study) at `3a3ab2d1` ran
all 112 solves serially with one native thread. Each [resource receipt](evidence/fastercap-full-study/resources)
records a hard `5 GiB` cgroup limit with swap disabled. No guard stopped
a solve. The highest sampled process-tree RSS was `1985.4 MiB` and the
highest working set was `3891.4 MiB`. The seven guarded stages took
`6.36 h` in total.

- `KPEX 0.15.0`, Python `3.12.3`, NumPy `2.4.2`, `KLayout` module `0.30.14` with no executable required
- `IIC-OSIC-TOOLS` image `df6a8e5882c3`, Linux `aarch64`
- `FasterCap 6.4.0`, executable SHA-256 `4791a971ae7bc725e3ed10ea59541275f656df6066be73f0e56b386482f16533`
- Native reports identify revision `171f2462fc33b1e67e8d02227c7d141fe95ee3ee` with `source_dirty` set, so that revision alone cannot identify the binary
- Native logs retain the warning about skipped dummy dielectric–dielectric interfaces
