# Panel refinement for the `met1`–`met2` fringe pilot

At `-m 0.0001171875`, the `met2`–substrate reciprocity error fell to
**2.213 aF** against a **4.595 aF** allowance. The three finest settings
passed the matrix checks and both successive comparisons. The
[follow-up qualification](requalification.md) found a remaining
sensitivity to the initial mesh. The full fringe sweep remains on hold.

[Full sweep](evidence/fastercap-pilot/panels-24um/qualification/qualification.pb.json) ·
[Finer levels](evidence/fastercap-pilot/panels-24um/fine-qualification/qualification.pb.json) ·
[Resource receipts](evidence/fastercap-pilot/panels-24um/resources)

## What changed

The [earlier pilot](pilot-report.md#larger-margins-and-initial-mesh-at-24-µm)
found a reciprocity failure between `met2` and the substrate at two
initial mesh areas. This study keeps the original `4 µm²` initial
maximum area and varies only the manual `FasterCap` panel refinement
parameter `-m`. The `domain-24` collection supplies the original setting
and all new runs use the same prepared case. The solver input files
match byte for byte, including all 21,917 input panels.

- Nominal `sky130A` case `w138_r046_oN023_l004` with `24 µm` physical stack margin
- `A` on `met1`, `B` on `met2`, `subs` as the substrate
- Initial minimum angle `30°`, GMRES tolerance `1e-8`, interaction ratio `0.5`
- Single-threaded manual refinement with automatic tolerance disabled

## Reciprocity and successive changes

Each coupling below is the magnitude of the off-diagonal Maxwell
entry, with charge on the left and excitation on the right. The
reciprocity error is the absolute difference between the two native
directions. The allowance is the greater of `2 aF` and `2%` of the
larger magnitude at that setting. Values are in aF. The original
setting is in bold.

| `-m` | Refined panels | `B ← subs` | `subs ← B` | Error | Allowance | Reciprocity |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 0.000390625 | 28,257 | 230.695 | 226.619 | 4.076 | 4.614 | Pass |
| 0.00029296875 | 33,524 | 230.336 | 225.739 | 4.597 | 4.607 | Pass |
| 0.000244140625 | 38,876 | 231.033 | 225.709 | 5.324 | 4.621 | Fail |
| **0.0001953125** | 46,893 | 230.373 | 224.919 | 5.454 | 4.607 | Fail |
| 0.00017578125 | 51,022 | 230.207 | 224.530 | 5.678 | 4.604 | Fail |
| 0.00015625 | 56,500 | 229.710 | 224.650 | 5.059 | 4.594 | Fail |
| 0.00013671875 | 65,065 | 229.525 | 225.184 | 4.340 | 4.590 | Pass |
| 0.000126953125 | 69,976 | 229.717 | 226.348 | 3.369 | 4.594 | Pass |
| 0.0001171875 | 75,152 | 229.771 | 227.558 | 2.213 | 4.595 | Pass |

![Reciprocity error and the two directed coupling magnitudes across nine panel counts](panel-refinement.png)

The first two settings also passed reciprocity, but the error then
crossed the limit. The `A ← B` coupling changed from `445.168 aF` at
the coarsest setting to `465.966 aF` at `-m 0.00013671875`. Agreement
between the two substrate directions on a coarse mesh alone would
therefore be a poor basis for choosing the reference.

The full sweep is `REJECTED` because four settings failed reciprocity
on the `B`–`subs` pair. All eight successive comparisons passed.
These comparisons check changes in each entry separately, so a
persistent difference between two directions can survive them.

After the first finer pass at `-m 0.00013671875`, two further solves
tested whether the improvement persisted. A separate study uses
these three finest levels from the same sweep. Its `ADAPTIVE_MESH_REFINEMENT`
axis is `STABILIZED`. Both changes passed for all eight entries,
including the two wire diagonals and both directions of all three
pairs. The largest changes used `25.6%` and `26.6%` of the respective
allowances, both on `subs ← B`.

This is numerical evidence for one geometry. The `subs ← B` magnitude
still increased by about `1.2 aF` at each of the last two steps.
The result does not establish a limiting value or agreement with silicon.
The [repeat study](requalification.md) checks GMRES tolerance, initial
mesh area and physical stack margin at the new `-m`.

## Offline replay

Verify the [archive hashes](evidence/fastercap-pilot/SHA256SUMS)
from the repository root. The earlier archive supplies `domain-24`.
Both studies share the new collections. No solver is required.

For the CLI commands below, first [verify the full local archives](../replay.md#full-replay-with-local-archives).
The [compact replay tests](../replay.md#check-the-compact-evidence) work with the checkout alone.

```sh
root="$PWD/calibration/sky130A/nominal/magic-compatible/fringe/evidence/fastercap-pilot"
panels="$root/panels-24um"
(cd "$root" && shasum -a 256 -c SHA256SUMS)
replay=$(mktemp -d)
tar -xJf "$KPEX_CALIBRATION_ARCHIVES/sky130-fringe--fastercap-pilot--additional-collections.tar.xz" -C "$replay"
tar -xJf "$KPEX_CALIBRATION_ARCHIVES/sky130-fringe--fastercap-pilot--panels-24um--collections.tar.xz" -C "$replay"
cp "$panels/study.pb.json" "$panels/fine-study.pb.json" "$replay/"
kpex calibrate qualify --study "$replay/study.pb.json" --out-dir "$replay/qualification"
kpex calibrate qualify --study "$replay/fine-study.pb.json" --out-dir "$replay/fine-qualification"
```

Both commands write reports and return `1`. The first retains the
failed settings. The second reports the case as `INCOMPLETE` because
that study contains only the manual refinement axis.
The nine collections and both reports replayed byte for byte in the
original Linux environment.

## Rerunning the experiment

Prepare a copy of the [pilot specification](pilot-patterns.pb.json)
with only `domain_margin_um` set to `"24"`. Use the same manifest
for every run. Follow the [guarded pilot procedure](README.md#generate-and-prepare)
with `--mesh-max-area-um2 4`, `--fastercap-gmres-tolerance 1e-8` and
`--fastercap-mesh-refinement` set to the corresponding `-m` value
above. Use a fresh output directory for each solve and collection.

The eight new stages took `35.8 min` in total, one solve and one native
thread at a time. The finest took `445 s` of the `900 s` deadline and
peaked at `3230.4 MiB` process-tree RSS and `4250.5 MiB` cgroup
working set. No guard stopped a solve. The hard limit was `5 GiB`
with swap disabled and an early stop at `4608 MiB` working set.
This leaves little headroom for larger geometries.

The [pilot execution record](pilot-report.md#execution) identifies the
same software and binary. The original `FasterCap 6.4.0` executable
reports local source changes. The collections pin the executable
SHA-256 and retain the warnings about skipped equal-permittivity
interfaces.
