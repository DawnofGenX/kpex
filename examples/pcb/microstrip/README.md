# Capacitance per metre of straight PCB traces

Generate a line, resolve it once and export that same scene for each solver.
The report fits the total capacitance of `SIG` as `Cii(L) = C′L + Cend`.
The slope `C′` is the capacitance per unit length in pF/m. A good fit alone
leaves mesh convergence and physical accuracy open.

## Cross sections

The last column quotes the separate 2-D calculations in
[#760](https://github.com/iic-jku/kpex/issues/760). These are comparison values,
with no measured hardware data.

| Generator options | Signal width | Ground | Comparison (pF/m) |
| --- | ---: | --- | ---: |
| `--air` | 250 µm | Lateral rails, 250 µm gaps | 22.95 on a 6.25 µm grid |
| `--layers 2 --gap-um 300` | 250 µm | Lateral rails and `B.Cu` | 67.3 |
| `--layers 2 --gap-um 350` | 250 µm | Lateral rails and `B.Cu` | 64.1 |
| `--layers 2` | 300 µm | `B.Cu` | 47.4 |
| `--layers 4` | 200 µm | `In1.Cu` | 86.2 |

The bare Gerber boards use the `d887` scenario (laminate εr 4.5), 35 µm
outer copper and no solder mask. The two-layer `jlcpcb-2layer-1.6mm` stack has
1,510 µm of dielectric between copper faces. Repeat the two-layer runs with
`--comparison-depth` to model the quoted 1.6 mm bottom-pour depth as **1,600 µm
of dielectric**. The resulting `stack.pb.json` records this assumption.
The four-layer `JLC04161H-7628` stack puts 210.4 µm between the signal and
the 15.2 µm inner plane. The other inner foil and bottom foil have no copper.

The board is 10 mm wide with 1 mm beyond each trace end. Coplanar lines
have two 3 mm wide rails extending the full board length. On the board,
one 0.40 mm finished via per rail connects it to `GND` on the bottom foil.
The 25 µm plated walls are centred on the rails 0.5 mm from the near edge.
These fixed end connections, side-ground widths and continuous foil thicknesses
are modeling choices. The original 2-D grid treatment of the foil edges and
the exact lateral extent of the board pours remain unverified.

The `--air` model uses `PEX25D` directly. Both rails are held at `GND`,
with external connections outside the model. There is no substrate or
bottom plane. One grid interval of the cited calculation (6.25 µm) serves
as the assumed metal thickness. For the **open**, infinitely thin and
laterally unbounded limit, `k = width / (width + 2 gap) = 1/3`.
The independent check evaluates `4 ε₀ K(k) / K(√(1 − k²))`, about
22.6536 pF/m. Here `K` uses the elliptic modulus.
[Zhong, equations 2.95–2.97](https://knowledge.uchicago.edu/record/1723/files/Zhong_uchicago_0330D_14694.pdf#page=37)

`--grounded-box` places the inner walls at `x = −1, 11 mm` and `z = −3, 5 mm`,
with 1 mm clearance beyond either board end. This gives a 12 × 8 mm transverse
box. The physical window includes 500 µm of air on each face. Omitting
`--grounded-box` sets zero potential at infinity and preserves the physical
window. Keep open and enclosed results in separate series.

## Prepare a series

Run from the repository root with the PCB import and export providers installed.
Each run creates a new directory. Keep the emitted stem as the deck prefix.
Generate fresh decks for the via-connected coplanar lines. Older exports
could displace oblique panels around the plated bores.

```sh
(
  set -e
  for length in 10 20 30 40; do
    dir="run$length"
    stem="microstrip-4-box-${length}mm"
    python -m examples.pcb.microstrip.make_coupon "$dir" --layers 4 --grounded-box --length-mm "$length"
    scene="$dir/$stem.pex25d.scene.pb"
    pex25d export "$scene" --to fastercap --delaunay-b 0.2 --delaunay-amax 2000000 \
      --out-dir "$dir/coarse" --prefix "$stem"
    pex25d export "$scene" --to fastercap --delaunay-b 0.2 --delaunay-amax 500000 \
      --out-dir "$dir/fine" --prefix "$stem"
  done
)
```

For the optional finite-element comparison, use versions of the `gmsh`
and `palace` plugins that support finite references and slabs. For each
grounded scene prepare an initial coarse mesh. For example, for 10 mm use

```sh
pex25d export run10/microstrip-4-box-10mm.pex25d.scene.pb --to palace \
  --option outer_boundary=ground --option mesh_size_edge_um=300 \
  --option mesh_size_max_um=1250 --out-dir run10/palace
```

Check `config.json` for a grounded exterior and `mesh.json` for the two
terminals and the micrometre length scale. The surface-charge model has a
separate `KPEX_EXTERIOR` conductor held at zero during signal excitation.
The finite-element model grounds that wall directly. Compare the `SIG`
diagonal with `GND` clamped in both.

Run one solve at a time under a verified 5 GiB hard memory limit covering
all child processes, with no swap, one thread and a wall-clock deadline.
Keep the resource log and the original deck, settings and numerical reports
for each length and mesh. Start with the coarse mesh. The historical
`FasterCap` arguments in each deck directory were
`-b -i -v -m0.1 -t0.00001 -d1 --report=report.json <stem>.lst`.

## Compare saved results

Use the generator's geometry options and report paths in order of increasing
length. Each report must identify its own input list. The fine and coarse reports
at each length must differ in content. The example uses an
absolute fit budget of 10 fF.

```sh
python -m examples.pcb.microstrip.summarize --layers 4 --grounded-box \
  run10/fine/report.json run20/fine/report.json run30/fine/report.json run40/fine/report.json \
  --coarse run10/coarse/report.json run20/coarse/report.json run30/coarse/report.json run40/coarse/report.json \
  --residual-budget-ff 10
```

The fit uses 10, 20 and 40 mm. The intercept accounts for both ends.
The held-out error at 30 mm is predicted minus simulated `Cii`, normalized
by `C′ × 30 mm`. In the table `C[drive;body]` denotes the charge induced on
`body` by unit voltage on `drive`. Mutual terms keep both directions. The
closed-box diagnostic sums induced charge including the wall, divided by
the driven charge. For the full 10 mm native matrix, run
`python -m examples.pcb.report_capacitance run10/microstrip-4-box-10mm.pex25d.scene.pb run10/fine/report.json --net SIG --native-matrix run10/native.pb.json`.

To add a `Palace` comparison, convert each completed run with its actual
terminal tags. For example, from `run10/palace` after verifying the grounded
boundary and terminal identities, run

```python
from pathlib import Path
import json
from google.protobuf.json_format import MessageToJson
from klayout_pex_plugins.palace.results import read_matrix
from kpex_protobuf.kpex.result.capacitance_matrix_pb2 import ElectrostaticBoundaryConditions

groups = json.loads(Path("mesh.json").read_text(encoding="utf-8"))
terminals = {entry["tag"]: entry["name"] for entry in groups["terminals"]}
native, measured = read_matrix(Path("postpro/terminal-C.csv"), terminals, ["SIG"], "GND",
                               ElectrostaticBoundaryConditions.GROUND)
with Path("microstrip-4-box-10mm.pb.json").open("x", encoding="utf-8") as output:
    output.write(MessageToJson(native))
```

Pass the four files to `--palace`, each named `<stem>.pb.json`. The script
checks names, axes, units and the declared boundary. For every mesh and
engine it rejects nonpositive diagonals or positive off-diagonal entries
before comparing slopes. Retain the matching
scene and execution records to establish provenance. The `terminal-C.csv`
matrix comes from field energy, so its symmetry gives no independent
reciprocity check.

The provisional targets in [#760](https://github.com/iic-jku/kpex/issues/760)
are 1% for the refinement change relative to the finer slope, 1% for the
held-out error, 3% between engines relative to their mean slope and 2% for
the open analytical check. A fit budget pass addresses only the residuals.
Investigate differences above 5% against a matched 2-D geometry, including
the foil thickness, end treatment and reference boundary.

## Historical enclosed microstrip runs

`FasterCap 6.4.0` used `b = 0.2` and maximum initial triangle areas of 2.0
and 0.5 mm². The two-layer board used the physical 1.510 mm core.

| Board | `C′`, 2.0 mm² | `C′`, 0.5 mm² | 30 mm `Cii` simulated / predicted, 0.5 mm² | Holdout error |
| --- | ---: | ---: | ---: | ---: |
| 2 layers | 41.19 pF/m | 41.95 pF/m | 1.2678 / 1.2746 pF | +6.84 fF (+0.54%) |
| 4 layers | 63.50 pF/m | 72.80 pF/m | 2.1768 / 2.1854 pF | +8.56 fF (+0.39%) |

**Both slopes miss the refinement target.** The changes were 1.8% and 12.8%.
At 30 mm, the magnitudes of the raw signal-to-ground and ground-to-signal
entries differed by 13.9% and 10.5% relative to their mean. Charge sums were
−14.3% and −9.4% of the signal charge.

A separate test split only the two broad faces of the 40 mm two-layer trace.
Four cells across its width and 134 along its length replaced 32 triangles
with 1,072 per face. With all other panels and solver settings fixed, the
signal–ground reciprocity discrepancy fell from 14.69% to 7.65% and the
magnitude of charge imbalance from 14.91% to 4.86% of signal charge. This
identifies the trace mesh as one source of error. Further refinement, a
matched-engine solve and the coplanar runs remain open.

See also the [through-via coupon](../via/README.md) and
[masked board with a neighbouring net](../board/README.md).
