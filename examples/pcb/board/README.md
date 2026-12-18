# Total net capacitance on a masked four-layer board

This 3 × 2 mm synthetic board exercises a finite `GND` plane, an adjacent
`SENSE` trace and an unnamed floating island. The `SIG` net includes a bend,
pads on both faces and a plated barrel through the stack. All artwork and
drills were drawn in millimetres for redistribution with this example.

| Feature | Geometry |
| --- | --- |
| `SIG` | 0.16 mm wide on `F.Cu` from (0.60, 0.60) through (2.30, 0.60) to (2.30, 1.30) |
| Through connection | 0.66 mm square pads, 0.40 mm finished bore, assumed 25 µm plating outward |
| `GND` | `In1.Cu` pour with a 0.80 mm antipad around the barrel |
| `SENSE` | 1.20 × 0.14 mm on `F.Cu`, centred at (1.40, 1.05) |
| Floating island | 0.60 × 0.25 mm on `F.Cu`, centred at (1.40, 1.425) |
| Material removed | 0.30 mm square corner notch and a 0.18 mm nonplated hole through the pour |
| Mask windows | 0.76 mm square on the top pad, 0.26 mm at the trace end and 0.56 mm on the bottom pad |

The `fabrication` scenario of `JLC04161H-7628` supplies the material
properties. The two negative-polarity solder mask images specify the
openings. The model uses vertical coating over copper and laminate, open
bores and an open exterior with zero potential at infinity.

From the repository root, prepare the scene and export a fresh deck.
Older decks could displace oblique side panels around the bores and bend.

```sh
pex25d import examples/pcb/board/artwork --from gerber \
  --supporting settings=examples/pcb/board/settings.pb.json -o board.pex25d
pex25d resolve board.pex25d --strict -o board.pex25d.scene.pb
pex25d export board.pex25d.scene.pb --to fastercap --delaunay-b 0.2 --delaunay-amax 50000 \
  --out-dir board-deck --prefix board
```

For a numerical run use `board.lst` from `board-deck` with
`--report=report.json`. Apply the [solver resource controls](../README.md#solver-resource-controls)
and retain the complete native report. Read it with the same resolved scene.

```sh
python -m examples.pcb.report_capacitance board.pex25d.scene.pb board-deck/report.json \
  --net SIG --native-matrix matrix.pb.json
```

The first table gives the total capacitance `Cii` of `SIG` and directed
mutual terms `−Cij` in pF with all other bodies at zero volts. `GND` appears
separately as the finite reference. The two coupling columns excite the
signal and the other body in turn. The reciprocity discrepancy is the
absolute directional difference divided by the mean magnitude.
The saved `MaxwellCapacitanceMatrix` retains the complete native matrix in
farads with excitation rows, including the floating island.

For the physical floating island, read the second table. In charge-row
form, partition the matrix into retained terminals `r` and floating bodies
`f`. Solving `Cff Vf = −Cfr Vr` enforces zero net charge on **each** island.
The resulting response is `Crr − Crf Cff⁻¹ Cfr`. The reduced total capacitance includes
all paths to ground, neighbours and the open exterior. It can differ from
the sum of listed mutual terms.

The reporting test uses a known capacitor network to check this calculation.
The board itself has no qualified solver result. The pads, bend and barrel
add fields absent from a straight-line model. The antipad, bores, board
edge and mask windows change the dielectric and conductor boundaries.
Refine the mesh near those features and vary uncertain plating and material
values separately before using a numerical coupling. The
[bare via example](../via/README.md) shows why the directional discrepancy
matters.
