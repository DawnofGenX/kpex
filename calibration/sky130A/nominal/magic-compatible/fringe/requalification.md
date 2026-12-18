# Rechecking the directional fringe pilot

**Keep the full sweep on hold.** The finer `FasterCap` setting brought the
`met2`–substrate reciprocity error within budget on three initial meshes.
The change in substrate charge between the last two meshes still exceeds
its allowance.

The [panel sweep](panel-refinement.md) varied the manual refinement
parameter at one initial mesh. Here each series ends at the same
`panel-60` reference on nominal `sky130A` case `w138_r046_oN023_l004`.
The physical stack margin is `24 µm`, initial maximum triangle area
`4 µm²`, GMRES tolerance `1e-8`, manual refinement `-m 0.0001171875`,
minimum angle `30°` and interaction ratio `0.5`. Each series varies
one control. The original workflow and fit budget are unchanged.

## Why reciprocity alone is insufficient

Each positive coupling below is the negative of a native Maxwell entry
in aF. The conductor on the left carries the charge. The right-hand
conductor is excited. `B` is the plate on `met2`, above `A` on `met1`.

| Initial area (µm²) | Input panels | Refined panels | `B ← subs` | `subs ← B` | Reciprocity error | Allowance |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 13,925 | 74,700 | 229.631 | 232.576 | 2.945 | 4.652 |
| 8 | 16,356 | 75,030 | 229.527 | 232.795 | 3.268 | 4.656 |
| 4 | 21,917 | 75,152 | 229.771 | 227.558 | 2.213 | 4.595 |

Reciprocity compares directions **within** a solve, using the larger
magnitude of the pair. Mesh refinement compares each direction **across**
solves, using that entry's magnitude at the final level. Both use the
larger of `2 aF` and `2%` of the applicable magnitude.

The `8 → 4 µm²` step changes `subs ← B` by `5.237 aF` against
`4.551 aF` allowed. The reverse changes by only `0.244 aF`.
Averaging the two directions would hide the failure. The seven other
tracked entries pass both steps, including both directions of the
`met1`–substrate and `met1`–`met2` couplings.

## Independent checks

Both GMRES tolerance steps pass. The largest fraction of any entry's
budget is `1.31%` on the `1e-4 → 1e-6` step and less than `0.01%` on
`1e-6 → 1e-8`. All three runs use 75,152 refined panels. The two
[manual refinement steps](panel-refinement.md) at the same reference
also pass. Tightening GMRES does not account for the observed mesh
sensitivity.

Both directions of the mutual coupling miss the first stack-margin
step. From `16` to `20 µm` the magnitudes fall by `10.620 aF` for
`A ← B` and `10.918 aF` for `B ← A`, against allowances of
`9.320` and `9.329 aF`. All eight entries pass from `20` to `24 µm`.
One passing change does not establish stabilization.

The [qualification report](evidence/fastercap-pilot/requalification-24um/qualification/qualification.pb.json)
therefore records `INCOMPLETE` for both initial mesh area and physical
stack margin. All nine matrices pass the physical checks. No fit or
candidate follows from this pilot.

## A finer initial mesh

A [separate comparison](evidence/fastercap-pilot/requalification-24um/finer-mesh-qualification.pb.json)
adds a `2 µm²` initial mesh at the same margin, panel setting and GMRES
tolerance. It has 32,933 input panels and 77,176 refined panels.
The mutual coupling remains within its change budget in both directions.
For the substrate pair, `B ← subs` is `229.617 aF` and `subs ← B` is
`218.354 aF`. The `11.264 aF` reciprocity error exceeds the `4.592 aF`
allowance. This series is `REJECTED`.

The new final level sets the allowance for every mesh transition in
this comparison. The `4 → 2 µm²` change in `subs ← B` is `9.205 aF`
against `4.367 aF` allowed. The gain in reciprocity from panel refinement
at `4 µm²` does not carry over to this finer initial mesh.

## Reproduction

Use the [original execution environment](pilot-report.md#execution)
and the [pilot commands](README.md#generate-and-prepare) with the reference
settings above. Change only `--mesh-max-area-um2` or
`--fastercap-gmres-tolerance` for the corresponding checks. For the
margin series prepare one pilot at each `domain_margin_um`. Use a fresh
output directory for every solve and every collection.

The [resource records](evidence/fastercap-pilot/requalification-24um/resources)
include an [interrupted run](evidence/fastercap-pilot/requalification-24um/stopped.tar.xz)
at `16 µm`. Its working set reached `4639.5 MiB`, above the
`4608 MiB` guard threshold. A separate attempt completed at `4350.9 MiB`
under the same `5 GiB` hard limit, with swap disabled and one solver
thread. The preparation manifest and solver inputs matched byte for byte.
Only the completed attempt enters the study.

For offline replay from the repository root, use the same source build
as the [panel study](panel-refinement.md#offline-replay). The archives
share the earlier three finest manual panel settings.

For the CLI commands below, first [verify the full local archives](../replay.md#full-replay-with-local-archives).
The [compact replay tests](../replay.md#check-the-compact-evidence) work with the checkout alone.

```sh
root="$PWD/calibration/sky130A/nominal/magic-compatible/fringe/evidence/fastercap-pilot"
study="$root/requalification-24um"
(cd "$root" && shasum -a 256 -c SHA256SUMS)
work=$(mktemp -d)
tar -xJf "$KPEX_CALIBRATION_ARCHIVES/sky130-fringe--fastercap-pilot--panels-24um--collections.tar.xz" -C "$work"
tar -xJf "$KPEX_CALIBRATION_ARCHIVES/sky130-fringe--fastercap-pilot--requalification-24um--collections.tar.xz" -C "$work"
cp "$study/study.pb.json" "$study/finer-mesh-study.pb.json" "$work/"
kpex calibrate qualify --study "$work/study.pb.json" --out-dir "$work/main"
kpex calibrate qualify --study "$work/finer-mesh-study.pb.json" --out-dir "$work/finer"
```

Each command writes a report and exits with status `1`. Recollection
and qualification reproduced both studies byte for byte in the original
Linux environment. The offline test verifies both reports and the
failing directions without launching a solver.

```sh
poetry run pytest tests/calibration/fringe_example_test.py -k mesh_change_exceeds_budget
```
