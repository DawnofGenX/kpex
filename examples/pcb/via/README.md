# Four-layer through-via coupon

The 2 × 1.5 mm synthetic board has a 0.25 × 0.20 mm corner notch. A 0.40 mm
finished plated hole joins the two square `SIG` pads through all four copper
layers. The settings specify 25 µm plating outward from the finished bore.
`In1.Cu` carries a finite `GND` pour with a 0.68 mm antipad around `SIG`.
A separate 0.20 mm nonplated hole passes through `GND` and the laminate.
The `fabrication` scenario specifies the plies. The settings omit solder
mask on both faces. All artwork and drills were drawn for this example and
use millimetres.

From the repository root, prepare the open-boundary scene and deck.

```sh
pex25d import examples/pcb/via/artwork --from gerber \
  --supporting settings=examples/pcb/via/settings.pb.json -o via.pex25d
pex25d resolve via.pex25d --strict -o via.pex25d.scene.pb
pex25d export via.pex25d.scene.pb --to fastercap --delaunay-b 0.2 --delaunay-amax 50000 \
  --out-dir via-deck --prefix via
```

Apply the [solver resource controls](../microstrip/README.md#prepare-a-series)
for a numerical run. The historical `FasterCap` arguments in `via-deck` were
`-b -v -m0.00001 -t0.00001 -d1 --report=report.json via.lst`.
Read the saved report with the resolved scene from the repository root.

```sh
python -m examples.pcb.report_capacitance via.pex25d.scene.pb via-deck/report.json --net SIG
```

The two coupling columns give induced charge per volt with `SIG` excited
and with the other body excited, both using the mutual-capacitance sign
convention. Supply `--input-list NAME` if the recorded filename differs from
the scene stem plus `.lst`. Use `--native-matrix matrix.pb.json` to save
the complete directed matrix in farads.

The historical run predates the correction to oblique sidewall projection.
Regenerate the deck before using the via for a capacitance comparison.
The earlier export could displace the side panels of the bore from the
horizontal faces of the copper. The following values document the old run.

`FasterCap 6.4.0` used 22,879 panels in the single-worker
5 GiB container. The signal diagonal was 0.438 pF. Exciting `SIG` yielded
0.541 pF of mutual capacitance to `GND`, while exciting `GND` yielded
0.402 pF to `SIG`. The two directions should agree by electrostatic
reciprocity. Their 29.4% difference, relative to their mean, indicates
insufficient accuracy for a coupling specification.

For patterned mask, a neighbouring net and zero-charge reduction of
floating copper, see the [whole-board example](../board/README.md).
