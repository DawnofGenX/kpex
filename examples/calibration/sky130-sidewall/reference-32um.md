# Numerical qualification at the 32 µm reference

KPEX recorded **`STABILIZED`** for the `met1` pilot geometry. All eight
tracked entries met their allowances on both transitions of each required
axis. The proposed full workflow uses the same controls. The qualification
covers two `1 µm × 4 µm` nominal `sky130A` wires at a `0.28 µm` drawn gap.
The other geometries in the length-and-gap study still need their own
qualification and the coefficient fit needs that wider evidence.
[Study](evidence/fastercap-reference-32um/study.pb.json) ·
[Qualification report](evidence/fastercap-reference-32um/qualification.pb.json)

The `32 µm` reference used a `4 µm²` initial maximum triangle area,
`1e-8` GMRES tolerance, and an open FasterCap exterior. The domain series
reused the `24 µm` collection from the [prior check](enlarged-margin.md),
whose `20→24 µm` change exceeded budget. The new `24→28→32 µm` series,
the `16→8→4 µm²` initial-mesh series at `32 µm`, and the
`1e-4→1e-6→1e-8` GMRES series at `32 µm` all passed. Native and grounded
matrices also passed physical and reciprocity checks at every level.

## Entry-wise changes

Off-diagonal entries are positive couplings `−C[charge ← excitation]`.
The two grounded diagonal entries use `C` directly. Shifts are finer minus
coarser in the same convention. Values are in aF. The allowance is the greater
of `2 aF` and `2%` of each entry magnitude at the shared `32 µm` reference.

| Charge ← excitation | Reference | Allowance | Margin 24→28 | Margin 28→32 | Mesh 16→8 | Mesh 8→4 | GMRES 1e-4→1e-6 | GMRES 1e-6→1e-8 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `A` ← `B` | 378.434722 | 7.568694 | -1.617363 | +0.275663 | +0.175070 | -0.154263 | +0.000880 | +0.000011 |
| `B` ← `A` | 378.321562 | 7.566431 | -1.236849 | -0.146537 | +0.207875 | -0.227151 | -0.001597 | +0.000036 |
| `A` ← `subs` | 437.210958 | 8.744219 | +1.517923 | +1.604806 | -0.536882 | +1.231101 | +0.010811 | +0.000043 |
| `subs` ← `A` | 433.940967 | 8.678819 | +1.470734 | +1.010373 | -3.207127 | -2.692198 | -0.003013 | +0.000003 |
| `B` ← `subs` | 437.128953 | 8.742579 | +1.810150 | +1.440557 | -0.057085 | +0.595314 | +0.015352 | +0.000162 |
| `subs` ← `B` | 433.812723 | 8.676254 | +1.263775 | +1.136515 | -2.465262 | -2.838926 | -0.007634 | +0.000032 |
| `A` ← `A` | 823.405934 | 16.468119 | -1.975791 | +0.358510 | -0.496462 | +0.712702 | -0.003034 | +0.000028 |
| `B` ← `B` | 823.194591 | 16.463892 | -1.493185 | -0.076603 | -0.052259 | +0.143647 | -0.005497 | +0.000035 |

The limiting entry has the largest absolute shift relative to its allowance.

| Axis | First transition | Second transition |
| --- | --- | --- |
| Domain margin | `A` ← `B` at 21.37% | `A` ← `subs` at 18.35% |
| Initial mesh | `subs` ← `A` at 36.95% | `subs` ← `B` at 32.72% |
| GMRES tolerance | `B` ← `subs` at 0.18% | `B` ← `subs` at 0.002% |

The domain series kept all 42 input triangles per wire byte-identical.
Both substrate surface files and 21 of 23 dielectric surface files changed
at each smaller margin relative to the reference. Physical stack extent
and the discretization of those surfaces varied together. In the GMRES
series all 32 input paths and hashes matched the reference. The native
`subs` diagonal, which is outside the tracked entries for this grounded
wire study, rose by `989.862 aF` and `991.030 aF` on the two margin steps.
Both changes exceed its corresponding `184.707 aF` allowance.

## Guarded runs

| New run | Input panels | Refined panels | Elapsed including export and collection (s) | Peak process-tree RSS (MiB) | Peak cgroup working set (MiB) | Peak cgroup memory including cache (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Margin `28 µm`](evidence/fastercap-reference-32um/domain-28-resources.txt) | 26,278 | 46,498 | 220.823 | 1839.4 | 3104.5 | 5119.3 |
| [Margin `32 µm`](evidence/fastercap-reference-32um/domain-32-resources.txt) | 32,749 | 47,750 | 242.698 | 1820.6 | 3090.0 | 5114.9 |
| [Mesh `16 µm²` at `32 µm`](evidence/fastercap-reference-32um/mesh-coarse-resources.txt) | 18,085 | 43,927 | 318.226 | 1795.1 | 3117.8 | 5119.0 |
| [Mesh `8 µm²` at `32 µm`](evidence/fastercap-reference-32um/mesh-medium-resources.txt) | 23,062 | 44,252 | 432.646 | 1744.6 | 3101.6 | 5118.7 |
| [GMRES `1e-4` at `32 µm`](evidence/fastercap-reference-32um/solver-coarse-resources.txt) | 32,749 | 47,750 | 282.957 | 1809.0 | 3143.0 | 5119.0 |
| [GMRES `1e-6` at `32 µm`](evidence/fastercap-reference-32um/solver-medium-resources.txt) | 32,749 | 47,750 | 230.984 | 1814.5 | 3141.5 | 5119.0 |

All six new runs completed under the `5 GiB` hard cgroup limit with swap
disabled and no increase in OOM counters. The receipts distinguish resident
memory and working set from cgroup memory including cache.

## Offline replay

Extract the committed [earlier margin archive](evidence/fastercap-enlarged-margin/additional-collections.tar.gz)
and the [new collections](evidence/fastercap-reference-32um/additional-collections.tar.gz)
into the same directory. The supplementary archive retains the six new original
collection trees and their dependencies. The [study](evidence/fastercap-reference-32um/study.pb.json)
reuses the exact `24 µm` collection from the earlier archive by relative path
and SHA-256. No solver is needed.

```sh
evidence=examples/calibration/sky130-sidewall/evidence
prior="$evidence/fastercap-enlarged-margin"
reference="$evidence/fastercap-reference-32um"
(cd "$prior" && shasum -a 256 -c SHA256SUMS)
(cd "$reference" && shasum -a 256 -c SHA256SUMS)
replay=$(mktemp -d)
cp "$reference/study.pb.json" "$replay/"
python -m tarfile -e "$prior/additional-collections.tar.gz" "$replay" --filter data
python -m tarfile -e "$reference/additional-collections.tar.gz" "$replay" --filter data
kpex calibrate qualify --study "$replay/study.pb.json" --out-dir "$replay/emitted"
cmp "$reference/qualification.pb.json" "$replay/emitted/qualification.pb.json"
```

The collections used KPEX source revision
`2013e16cbacd91899b11537a3d4b319afc40610e` and FasterCap `6.4.0` on
Linux `aarch64`. The native reports record FasterCap revision
`171f2462fc33b1e67e8d02227c7d141fe95ee3ee` with `source_dirty` set.

The archived qualification report was emitted by KPEX `0.15.0` using Python `3.14.6` and
NumPy `2.4.2` with Accelerate on macOS `26.6.2 arm64`. The byte comparison
uses that toolchain. Energy eigenvalues can differ in their last digits on
other builds.
