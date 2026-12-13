# Review a nominal `sky130A` capacitance candidate

Reproduce the `met1` sidewall decision from 112 saved `FasterCap` solves.
The example uses the generated `Makefile` to collect the native results,
qualify the matrices and fit the row. Export then compares two catalogs
through the production `KPEX/2.5D` extractor. No field solver is needed
for this replay.

## Prepare the study

Use the [source build](../../DEVELOPMENT.md#building) with the
[candidate exporter](https://github.com/iic-jku/kpex/tree/690710a7cceef5fcd8a316db3f41c9dccab26763)
and the [sidewall example with its recorded inputs](https://github.com/iic-jku/kpex/tree/48d2ab251aa2444190a4b78ca70bba5b0497282e/examples/calibration/sky130-sidewall).
Run from the repository root in one POSIX shell with GNU Make 3.81 or later.
If you keep the recorded inputs separately, set `sidewall` to the absolute
path of that checkout's `examples/calibration/sky130-sidewall` directory first.

```sh
set -eu
sidewall="${sidewall:-$PWD/examples/calibration/sky130-sidewall}"
evidence="$sidewall/evidence/fastercap-full-study"
work=$(mktemp -d)
echo "$work"
flow="$work/sidewall"
out="$flow/output/baseline"
analysis="$out/analysis/replay"

(cd "$evidence" && shasum -a 256 -c SHA256SUMS)
poetry run python -m kpex calibrate makefile \
  --specification "$sidewall/workflow-fastercap.pb.json" --out-dir "$flow"
poetry run make -C "$flow" help
poetry run make -C "$flow" prepare
```

The specification fixes the geometry, technology, holdouts, tolerances
and fit budget. The 16 geometries share three preparations at physical
stack margins of `24`, `28` and `32 µm`.
The [study report](https://github.com/iic-jku/kpex/blob/48d2ab251aa2444190a4b78ca70bba5b0497282e/examples/calibration/sky130-sidewall/full-study.md)
records the controls, platform, versions and executable digest.

## Collect and fit offline

Restore each run's own preparation, inputs, checkpoints and native outputs
under its run ID. Use the offline targets below. The default `all` target
includes live solves.

```sh
for bundle in mesh solver domain
do
  tar -xJf "$evidence/$bundle.tar.xz" -C "$work"
done
for run in mesh-coarse mesh-medium reference solver-coarse solver-medium domain-small domain-medium
do
  cp -R "$work/collected/$run/runs" "$out/runs/$run"
done
poetry run make -C "$flow" REPORT=replay qualify
cmp "$evidence/study.pb.json" "$analysis/study.pb.json"
```

The generated `study.pb.json` in `$flow` is a template. The one in
`$analysis` binds the actual collections by relative path and SHA-256.
Check that `cmp` succeeds and that all 16 cases are `STABILIZED`
in `$analysis/qualification/qualification.pb.json`. Then run the fit.

```sh
fit_status=0
poetry run make -C "$flow" REPORT=replay fit || fit_status=$?
test "$fit_status" -eq 2
test -s "$analysis/fit/fit-sidewall.pb.json"
```

Expect `fit-sidewall` to return `1` and `make` to return `2`. Inspect
`$analysis/fit/fit-sidewall.pb.json` before continuing. This completed
fit is `REJECTED` because the predicted coupling exceeds the solver value
by `12.341 aF` at the withheld `0.56 µm` gap and `16 µm` length, above
the `10 aF` budget. A missing report or unverifiable evidence stops review.

## Export and compare

Place the [candidate specification](../../protos/kpex/calibration/candidate.proto)
next to the study so that its paths resolve to this replay.

```sh
cat > "$analysis/candidate-specification.pb.json" <<'JSON'
{
  "schema_version": 1,
  "fits": [{
    "study_path": "study.pb.json",
    "qualification_path": "qualification/qualification.pb.json",
    "sidewall_fit_path": "fit/fit-sidewall.pb.json"
  }]
}
JSON
poetry run python -m kpex calibrate export-candidate \
  --specification "$analysis/candidate-specification.pb.json" \
  --base-catalog "$PWD/kpex_protobuf/tech/sky130A/catalog.pb.json" \
  --out-dir "$work/export"
```

The standalone `$work/export/review/catalog.pb.json` preserves the
`nominal` default and adds the opt-in `calibration-candidate` scenario.
Read `$work/export/review/candidate.pb.json` for the decision and its effect.

- `RETAIN_BASE_COEFFICIENTS` keeps the full-pair coefficient `45.56 aF` and signed separation offset `+0.268 µm`
- `holdout_comparisons` contains seven layouts and 42 directed comparisons, including both substrate couplings
- Both catalogs predict `880.386 aF` for `A ← B` at the failing geometry, a residual of `−77.150 aF` against the solver

The fit includes local end corrections that the production formula omits.
Report fit residuals and production residuals separately. For accepted rows,
review `APPLY_FITTED_COEFFICIENTS` and the [combined catalog predictions](sky130-overlap/README.md#comparing-held-out-layouts).
If overlap changes, [refit the dependent fringe rows](sky130-overlap/README.md#refitting-fringe-with-a-proposed-overlap)
before export. The source catalog stays unchanged.

Check [plate displacements](../../testdata/rcx25/sky130A/plate_displacement/README.md#comparing-an-exported-candidate)
against the independent 3D references. The second command checks the
matched-coefficient `MAGIC` baseline separately with `--scale false`.

```sh
poetry run python -m tests.rcx25.plate_displacement_review \
  "$work/export/review" "$work/displacement.md"
poetry run pytest tests/rcx25/plate_displacement_test.py -k matches_magic -q
```

The combined export test exercises an accepted overlap row alongside
both possible substrate decisions using synthetic measurements. It checks
the software path independently of the field studies.

```sh
poetry run pytest -q \
  tests/calibration/candidate_test.py::test_combined_export_compares_holdouts_against_the_assembled_catalog
```

## Starting new measurements

The [overlap pilot](sky130-overlap/README.md#pilot-before-the-full-matrix)
shows how to prepare one case and run the coarsest setting first. For live
solves, verify the whole process tree has a hard `5 GiB` memory limit and
swap disabled. Use the resource guard with sampled RSS and a wall-clock
deadline through export and solving. Use one job and one thread per job.
Use a fresh `OUT` for new runs and a fresh `REPORT` for another analysis.
The [workflow guide](length/README.md) explains stage reuse and retry.

All backends share the [execution records](../../protos/kpex/result/solver_execution.proto)
and [matrix conventions](../../protos/kpex/result/capacitance_matrix.proto).
Keep the complete run and analysis trees together.

- `solve` writes a run manifest, per-case checkpoints and an automatic collection
- A completion record can include failed cases
- `collect` checks the declared files and hashes offline
- `COLLECTED` means the backend could read the raw result
- `qualify` checks physical diagnostics and independent refinement series, including the requested native pair directions

The grounded, padded `Palace` workflows require 80 solves for
[overlap](sky130-overlap/README.md) and 88 for
[substrate](sky130-substrate/README.md), plus 16 surface-placement probes
per study. Both vary physical stack extent and exterior padding separately.
The compact 64-solve archives used zero normal flux. They support historical
fit checks from native CSVs, including the [accepted overlap](sky130-overlap/eight-rectangle-study.md)
and [rejected substrate](sky130-substrate/study-report.md) fits. They cannot
qualify the grounded workflows or supply the complete collections required
for export.
