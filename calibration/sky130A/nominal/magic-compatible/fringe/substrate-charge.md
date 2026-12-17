# Where the fringe pilot's substrate charge changes

At `24 µm` physical margin the [initial mesh check](requalification.md#a-finer-initial-mesh)
found a `9.205 aF` change in substrate charge under `met2` excitation.
**The top and bottom faces move in opposite directions.** Their changes
partly cancel, and most of the remaining change occurs outside the
immediate wire footprint.

## Signed contributions

Excite `B` on `met2` at `1 V`. Ground `A` on `met1` and `subs`.
The table uses signed Maxwell entries in aF, with charge first.
A positive change in the negative off-diagonal means weaker coupling.

| `subs ← B` | `panel-60` (4 µm²) | `mesh-2` (2 µm²) | Change |
| --- | ---: | ---: | ---: |
| Top | −217.899 | −192.936 | +24.963 |
| Bottom | −6.894 | −24.294 | −17.400 |
| Sides | −2.765 | −1.123 | +1.642 |
| **Total from panels** | **−227.558** | **−218.353** | **+9.205** |
| Native matrix | −227.558 | −218.354 | +9.205 |
| Reverse entry `B ← subs` in the native matrix | −229.771 | −229.617 | +0.154 |

The printed densities also expose cancellation **within** a face.
At `4 µm²` the absolute contributions on the underside sum to
`230.173 aF`, compared with a signed sum of `−6.894 aF`.
At `2 µm²` those values are `190.207` and `−24.294 aF`.

Across the substrate the positive contributions alone sum to
`224.896` and `178.779 aF`. In the continuous electrostatic problem
the dielectric permittivities are positive and there is no free volume
charge. The potential lies between the grounded and excited potentials
by the [maximum principle](https://www-users.cse.umn.edu/~sverak/course-notes.pdf#page=148).
On a smooth grounded face the potential cannot decrease along the
normal pointing into the dielectric. The
[free surface charge](https://ocw.mit.edu/courses/6-007-electromagnetic-energy-from-motors-to-lasers-spring-2011/6454b42bacb9b79c50bebc714e76df6e_MIT6_007S11_lec05.pdf#page=11)
`−ε ∂V/∂n` is therefore nonpositive. Large positive panel contributions
indicate numerical error in the local charge distribution. The sums
alone cannot identify its cause or bound the error in the net coupling.

## Spatial extent

Project both wires onto the substrate. Their union spans
`x = 0…1.61 µm` and `y = 0…4 µm`. Expand this rectangle on all four
sides by multiples of the `2.1061 µm` vertical gap between the underside
of `B` and the substrate top. Clip the top and bottom triangles to
the rectangle, using the constant density of each printed panel.
The substrate sides are outside every rectangle.

| Expansion per side (µm) | Inside change (aF) | Outside change (aF) |
| ---: | ---: | ---: |
| 0 | −0.183 | +9.388 |
| 2.1061 | −2.202 | +11.407 |
| 4.2122 | −0.679 | +9.884 |
| 8.4244 | +4.452 | +4.753 |

At two gap lengths the outside contribution still exceeds the net
change. At four gap lengths the split is nearly even. The data support
checking the substrate and nearby dielectric interfaces over a broad
area before concentrating further refinement under the wires.
They do not single out the outermost boundary.

## Reconstruction and replay

The [archive](evidence/fastercap-pilot/substrate-charge/densities.tar.xz)
retains the native `-c` panel densities for both directions of the
`met2`–substrate pair, list files and full-precision reports. The original checkpoints
for `panel-60` and `mesh-2` are in
[`panels-24um`](evidence/fastercap-pilot/panels-24um/collections.tar.xz)
and [`requalification-24um`](evidence/fastercap-pilot/requalification-24um/collections.tar.xz)
respectively. To repeat the diagnostic with the [local originals](../replay.md#full-replay-with-local-archives),
replay each original `FasterCap 6.4.0` command with
`-c` added, using a fresh copy of the input directory and a fresh report path.
Keep the [original single-threaded limits](pilot-report.md#execution).
These are diagnostic runs outside the qualification study.

The numerical reports reproduce the original matrices, panel counts
and link counts exactly. Only the input path changes. For each conductor
triangle multiply the printed density by its area and the surrounding
relative permittivity from the corresponding `C` record. The substrate
uses `4.632` on top and `2.94` underneath and on the sides.
The [density writer](https://github.com/iic-jku/FasterCap/blob/171f2462fc33b1e67e8d02227c7d141fe95ee3ee/Solver/Autorefine.cpp#L1543-L1546)
divides the panel unknown by its area. The
[charge calculation](https://github.com/iic-jku/FasterCap/blob/171f2462fc33b1e67e8d02227c7d141fe95ee3ee/Solver/SolveCapacitance.cpp#L2121-L2137)
includes the permittivity factor. Apply the same `1e-6` length scale
as `KPEX` for the micrometre deck.

The six significant digits in printed coordinates and seven in
densities limit reconstruction precision. The panel sums for the
two directions differ from the full-precision values by at most
`0.00027 aF`. Use the native matrix for qualification.

From the repository root, verify and integrate the saved outputs offline.

```sh
(cd calibration/sky130A/nominal/magic-compatible/fringe/evidence/fastercap-pilot && shasum -a 256 -c SHA256SUMS)
poetry run pytest tests/calibration/fringe_charge_test.py -q
```
