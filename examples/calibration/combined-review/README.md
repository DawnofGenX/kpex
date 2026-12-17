# Combined `sky130A` candidate review

**Keep the shipped coefficients.** The grounded overlap fit passes its
`10 aF` budget. The production extractor already underestimates both
plate holdouts. Applying the fitted area coefficient alone increases
both errors and the worst fringe error. The sidewall, substrate and
directional fringe fits fail their own budgets. The review scenario is opt-in.

The [specification](candidate-specification.pb.json) combines four fits
from the same nominal technology and physical stack. The narrow and wide
substrate studies both claim the same `met1` row. Export them separately,
even though both retain that row. Both exports produce the same catalog
and capacitance dataset. Their reports identify different substrate evidence.

| Target | Stabilized layouts | Fit | Shipped → review |
| --- | ---: | --- | --- |
| [`met2` above `met1`](../sky130-overlap/grounded-rectangle-study.md) | 8/8 | Accepted | 147.570 → 147.299855 aF/µm² |
| [`met1` sidewall](../sky130-sidewall/full-study.md) | 16/16 | Rejected | Retain 45.56 aF and +0.268 µm |
| [`met1` substrate](../sky130-substrate/grounded-rectangle-study.md) | 8/8 per range | Rejected | Retain 26.009 aF/µm² and 36.253 aF/µm |
| [`met1` → `met2` and reverse](../sky130-fringe/grounded-study.md#rejected-fits) | 16/16 | Rejected | Retain 47.240 and 57.285 aF/µm |

Only the recorded overlap area coefficient enters the table. The
rectangle perimeter and constant and the wire end corrections remain
in the fit reports. The `nominal` default, all other scenarios and the
physical stack are unchanged. The fringe fit in the specification
records the accepted overlap study, qualification and fit digests.
The [nominal-overlap fit](../sky130-fringe/grounded-study.md#rejected-fits)
uses the same fields as a separate control.

## Production holdouts

Each export runs `KPEX/2.5D` on 18 held-out layouts with the same
`8 µm` halo and normalized fringe scaling in both scenarios. The seven
wire holdouts include one layout withheld by both length and gap. The
seven fringe holdouts include one withheld by both length and offset.
The two overlap rectangles and two substrate rectangles are distinct
cases even where their dimensions coincide.

The table gives the largest absolute residual and largest observed
refinement step per family, in aF. The maxima need not occur at the
same entry. The step covers the final two transitions of each numerical
axis. It measures sensitivity, without bounding the physical error.

| Study | Directed comparisons | Shipped | Review | Largest step |
| --- | ---: | ---: | ---: | ---: |
| Overlap | 12 | 638.760 | 646.054 | 11.615 |
| Sidewall | 42 | 197.045 | 197.045 | 16.933 |
| Substrate, narrow export | 4 | 320.943 | 320.943 | 29.790 |
| Substrate, wide export | 4 | 1464.712 | 1464.712 | 244.615 |
| Directional fringe | 42 | 486.272 | 488.167 | 12.355 |

**18 of 100 directed predictions change** in each export. All are
mutual couplings. Both substrate branches stay fixed.

- Both directions of the plate mutual coupling decrease by `7.294 aF` at `3 × 9 µm` and `8.104 aF` at `5 × 6 µm`
- All 14 mutual fringe entries change because the overlap coefficient also sets the fringe integration weights. Across the `1.15 µm` gap the error decreases by `0.157 aF` in each direction. The other six layouts get worse

The largest absolute fringe residual for each pair occurs at length
`16 µm` and offset `−0.92 µm`. These signed residuals in aF use the
production extractor without fitted end corrections.

| Pair | Shipped | Review |
| --- | ---: | ---: |
| `met1`–`met2` | −486.272 | −488.167 |
| `met1`–`subs` | +376.092 | +376.092 |
| `met2`–`subs` | +259.620 | +259.620 |

The [fringe](../sky130-fringe/grounded-study.md) and
[grounded plate measurements](../sky130-overlap/grounded-rectangle-study.md#production-holdouts)
use field energy. The wire comparisons preserve both directions
of the native surface-charge matrix. These comparisons use numerical
references and establish no agreement with silicon.

The [displacement report](displacement.md) uses the separate [finite-plate
references](../../../testdata/rcx25/sky130A/plate_displacement/README.md).
The same checks pass in both scenarios, covering one of 36 totals
and three of 27 changes from alignment. At `3 µm` width, a `200 nm`
translation raises the
predicted mutual coupling by `62.568 aF` with the shipped table and
`62.577 aF` with the candidate. Both 3D references predict a decrease.
This is the [known coincident-edge limitation](https://github.com/iic-jku/kpex/issues/729).
The matched-coefficient `MAGIC` check uses `--scale false` independently.

## Inspect without solver archives

Run from the root of a [source build](../../../DEVELOPMENT.md#building).
The [saved bundles](reviews.tar.xz) include both loadable catalogs,
their datasets and both `candidate.pb.json` reports. Only the two
machine-specific catalog paths in each report have been made relative.
The reports retain the exact specification, study, qualification and
fit digests. Install the matching `Palace` plugin for the solver metadata
and directed comparison checks.

```sh
poetry run pytest -q tests/calibration/combined_review_test.py
poetry run pytest -q tests/rcx25/plate_displacement_test.py -k matches_magic
```

To inspect individual predictions, extract the bundles into a new directory.

```sh
review=examples/calibration/combined-review
(cd "$review" && shasum -a 256 -c SHA256SUMS) || exit 1
work=$(mktemp -d)
tar -xf "$review/reviews.tar.xz" -C "$work"
echo "$work"
```

In each of `narrow/export/review` and `wide/export/review`, load
`catalog.pb.json` with scenario `calibration-candidate`. In
`candidate.pb.json`, each fit records the row values, decision and
retention reasons. Each `holdout_comparisons` entry includes its
validation dimensions, reference settings and directed couplings.
Residuals are prediction minus solver value in farads.

## Rebuild both candidates from complete collections

The original solver inputs are local and unpublished. The [replay
script](replay.sh) requires eight files from the [original archive
set](../full-archives.sha256) and two separate full batch returns.
Both returns are named `results.tar.gz` in their respective directories.

- Five overlap archives supply 80 collections from the two earlier mesh studies and the grounded mesh, margin and padding runs
- Three sidewall archives supply seven collections of 16 wires each
- The [substrate return](../sky130-substrate/grounded-rectangle-study.md#evidence-and-offline-replay) (422 MiB) supplies 88 completed collections per range
- The [fringe return](../sky130-fringe/grounded-study.md#offline-replay) (295.5 MiB) supplies 159 completed collections. The refitted study selects 144 by their original IDs. Both failed attempts stay outside the study

Set `KPEX_CALIBRATION_ARCHIVES` to the [local originals](../README.md#full-replay-with-local-archives)
and give the script both return paths and a new output directory.
Use a POSIX shell with `shasum`, `tar` supporting gzip and xz, and at
least `12 GiB` free. This replay used `KPEX 0.15.0`, Python `3.12.3`,
`KLayout 0.30.14` Python bindings, `kpex-plugin-palace 0.5.0` and
`kpex-plugin-gmsh 0.4.0`.

```sh
poetry run sh examples/calibration/combined-review/replay.sh \
  /path/to/substrate/results.tar.gz /path/to/fringe/results.tar.gz \
  "$PWD/combined-replay"
```

The script verifies the archives, restores the complete collections
beside their stored reports and runs `kpex calibrate export-candidate`
twice. The exporter replays qualification and fitting before comparing
the assembled technologies. The script compares the catalogs, fitted
datasets and displacement reports and runs the same regression checks
on the new output. It starts no field solver.

For a separate demonstration of preparation, collection and the
expected diagnostic exit on rejection, follow the [generated Makefile
walkthrough](../README.md#prepare-the-study).
