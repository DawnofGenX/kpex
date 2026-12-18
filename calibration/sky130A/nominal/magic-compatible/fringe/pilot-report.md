# Directional fringe pilot on nominal `sky130A`

The initial `16 µm` reference gave **`INCOMPLETE`**. All seven solves
ran successfully. Both stack-margin changes exceeded the numerical
allowance. The mesh and GMRES series passed at this reference.
At `24 µm` the `met2`–substrate pair failed reciprocity. Keep the
full sweep on hold.

[Initial study](evidence/fastercap-pilot/study.pb.json) ·
[Qualification](evidence/fastercap-pilot/qualification/qualification.pb.json) ·
[Resource receipts](evidence/fastercap-pilot/resources)

## Physical geometry

The [pilot](pilot-patterns.pb.json) selects the first training case of
the [workflow](workflow-fastercap.pb.json). It uses the same fixed stack,
`8 µm` halo, `HALO_NORMALIZED` scaling and nominal `met2` over `met1`
overlap input of `147.570 aF/µm²`.

- `A` is a `1.38 µm` wide `met1` wire
- `B` is a `0.46 µm` wide `met2` wire
- Both are `4 µm` long with a signed offset of `−0.23 µm`, giving `0.23 µm` transverse overlap

The two directions of a native matrix pair measure reciprocity. They do
not independently identify the two directional sideoverlap coefficients.
That requires several widths, offsets and lengths, an established overlap
input and independent holdouts. No fit or technology change follows from
this one case.

## Initial control series

At `16 µm` margin, the mesh series used initial maximum areas
`16 → 8 → 4 µm²` at GMRES tolerance `1e-8`. The GMRES series used
`1e-4 → 1e-6 → 1e-8` at `4 µm²`. Their largest changes used `6.27%`
and `1.15%` of the respective entry allowances, rounded up.
The margin series held `4 µm²` and `1e-8` fixed.
The allowance is the greater of `2 aF` and `2%` of each reference magnitude.

This table uses the **signed Maxwell entries** in aF, with charge on the
left and excitation on the right. Changes are the later entry minus the
earlier one. Bold changes exceeded the allowance. Negate the off-diagonal
entries to obtain positive circuit couplings.

| Entry | At 16 µm | 8 → 12 µm | 12 → 16 µm | Allowance |
| --- | ---: | ---: | ---: | ---: |
| `A ← B` | −466.6074 | **+12.9752** | **+13.1098** | 9.3321 |
| `B ← A` | −467.0780 | **+12.4961** | **+13.1472** | 9.3416 |
| `A ← subs` | −549.6482 | −8.6267 | −2.2719 | 10.9930 |
| `subs ← A` | −549.6776 | −8.1095 | −0.9315 | 10.9936 |
| `B ← subs` | −223.3002 | **−9.7853** | −4.0155 | 4.4660 |
| `subs ← B` | −225.8077 | **−10.2763** | −4.2524 | 4.5162 |
| `A ← A` | 1032.9192 | −16.1777 | −16.8558 | 20.6584 |
| `B ← B` | 709.2309 | **−14.5757** | **−14.9235** | 14.1846 |

The worst change used `228%` of the allowance on `subs ← B` in the
first step. The second step still exceeded budget on both mutual entries
and the `B` diagonal. No tracked entry was unresolved. Physical matrix
and reciprocity checks passed at each level, with a maximum reciprocal
difference of `2.54 aF` across the seven runs.

## Larger margins and initial mesh at 24 µm

The [margin comparison](evidence/fastercap-pilot/margin-24um/qualification/qualification.pb.json)
reused the `16 µm` reference and added `20` and `24 µm` with `4 µm²`
and `1e-8` unchanged. The `16 → 20 µm` changes passed. In the next
step, `A ← B` changed by `+9.5806 aF` against `9.1256 aF` allowed.
The reverse change was `+6.8678 aF` against `9.1863 aF`. Averaging the
two directions would hide the failure.

At `24 µm`, the native `B`–`subs` pair also failed reciprocity.
The [mesh comparison](evidence/fastercap-pilot/mesh-24um/qualification/qualification.pb.json)
kept that margin and GMRES tolerance, reused the `4 µm²` result and
added `8` and `2 µm²`. It held the manual `FasterCap` refinement
parameter at `0.0001953125` and the interaction ratio at `0.5`.

| Initial area (µm²) | Input panels | Refined panels | `B ← subs` (aF) | `subs ← B` (aF) | Absolute difference (aF) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 16,356 | 46,022 | −230.079 | −230.185 | 0.106 |
| 4 | 21,917 | 46,893 | −230.373 | −224.919 | 5.454 |
| 2 | 32,933 | 50,874 | −230.125 | −219.247 | 10.878 |

The `subs ← B` changes of `+5.266` and `+5.672 aF` both exceeded
the `4.385 aF` allowance. Every entry of the grounded
two-wire block passed both steps. Keeping the full native matrix is
essential to this decision.

Both additional studies are single-axis diagnostics. Both returned
`REJECTED` because of the reciprocity defect. Neither supplies the
other two required axes at its new reference. The evidence rules out
using these controls to start the full sweep. It does not establish
why the defect increases. The [panel refinement study](panel-refinement.md)
varies the solver's refinement independently at the same margin and
identifies a new setting for qualification.

## Offline replay

From the repository root, verify the [compact collections](evidence/fastercap-pilot/collections.tar.xz).
Each collection includes the original prepared case, manifest, input digests,
checkpoint, log and numerical report. The initial qualification returns
`1` and writes the `INCOMPLETE` report.

For the CLI commands below, first [verify the full local archives](../replay.md#full-replay-with-local-archives).
The [compact replay tests](../replay.md#check-the-compact-evidence) work with the checkout alone.

```sh
evidence="$PWD/calibration/sky130A/nominal/magic-compatible/fringe/evidence/fastercap-pilot"
(cd "$evidence" && shasum -a 256 -c SHA256SUMS)
replay=$(mktemp -d)
tar -xJf "$KPEX_CALIBRATION_ARCHIVES/sky130-fringe--fastercap-pilot--collections.tar.xz" -C "$replay"
cp "$evidence/study.pb.json" "$replay/"
kpex calibrate qualify --study "$replay/study.pb.json" --out-dir "$replay/qualification"
```

All 11 collections and the initial qualification report replayed byte for byte
in the original environment. The offline test verifies the saved report
against the native evidence and checks each over-budget direction separately.

The [additional archive](evidence/fastercap-pilot/additional-collections.tar.xz)
supplies the four new solves. Reuse the same directory to retain the
initial `16 µm` reference. Each additional qualification returns `1`
after writing a `REJECTED` report.

```sh
tar -xJf "$KPEX_CALIBRATION_ARCHIVES/sky130-fringe--fastercap-pilot--additional-collections.tar.xz" -C "$replay"
for study in margin-24um mesh-24um
do
  cp "$evidence/$study/study.pb.json" "$replay/$study.pb.json"
  kpex calibrate qualify --study "$replay/$study.pb.json" --out-dir "$replay/$study"
done
```

## Execution

Use the [guarded pilot procedure](README.md#generate-and-prepare) for the
coarse case. Change only the selected control for each additional solve,
with fresh output directories. For a different stack margin, change
`domain_margin_um` in a copy of the pilot specification and prepare it
again. Collect each run using its manifest. The study retains the pilot's
case and tolerance from the full workflow and binds the collection hashes.

The initial coarse solve refined 9,772 input panels to 46,973 panels.
The `16 µm` reference refined 13,386 to 47,395. Peak sampled process-tree
RSS was `2325.6 MiB` and peak working set was `3508.8 MiB` across the
initial seven solves. The four additional runs peaked at `1933.5 MiB`
RSS and `3568.1 MiB` working set. All 11 ran one at a time with a single native thread,
a `900 s` solver deadline, `5 GiB` hard cgroup memory limit and swap
disabled. All resource guards completed without intervention.

- `KPEX 0.15.0` at `c3e06a60`, Python `3.12.3`, NumPy `2.4.2`, `KLayout` module `0.30.14` with no executable required
- `IIC-OSIC-TOOLS` image `df6a8e5882c3`, Linux `aarch64`
- `FasterCap 6.4.0`, executable SHA-256 `4791a971ae7bc725e3ed10ea59541275f656df6066be73f0e56b386482f16533`
- Native reports identify revision `171f2462fc33b1e67e8d02227c7d141fe95ee3ee` with `source_dirty` set
- Logs retain warnings about skipped dummy dielectric–dielectric interfaces
