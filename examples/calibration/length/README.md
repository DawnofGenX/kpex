# Repeat a finite-length calibration study

For independent solves on a Linux server or a Mac with Docker Desktop, use
the [batch launcher](../../../scripts/calibration_batch/README.md) with the
same workflow specification.

Generate an editable workflow without preparing geometry or running solvers:

```sh
kpex calibrate makefile --specification examples/calibration/length/workflow.pb.json --out-dir study
cd study
make help
make all
```

The specification is a `CalibrationWorkflowSpecification` protobuf message encoded as JSON.
It selects four `sky130A` `met1` lengths, seven named refinement runs, qualification tolerances
and a `10 aF` fit budget. These settings are an experiment, not a promise of stabilization
on every platform or approval to replace a shipped coefficient.

Targets:
- `prepare` writes the finite patterns for each distinct domain margin
- `solve` runs the named refinements sequentially
- `solve-reference` runs one named experiment
- `collect-reference` recollects its saved evidence without a solver
- `collect`, `study`, `qualify` and `fit` are offline stages
- `all` executes the complete sequence and stops on a failed stage

Use GNU Make 3.81 or later with a POSIX shell and KPEX on the Python path.
Run `make limits` in the Linux container before solving. The hard memory cap
covers the entire Makefile process tree and must be at most `memory_limit_bytes`.
For this example, start the container with `--memory=5g --memory-swap=5g`.

- On `cgroup v2`, verify that `memory.swap.max` is zero
- On `cgroup v1`, also pass `--memory-swappiness=0` and use a host with swap disabled

The generated Makefile checks the limits before solving and uses one job and
one thread. Only the supervised batch launcher monitors swap throughout each
task and can run on a `cgroup v1` host with swap enabled.

Successful stages have checksums of their declared evidence. Repeating a target verifies
those bytes and reuses the result. Failed or interrupted stages retain their output without
a success stamp. Inspect and archive that output before retrying, or choose another output:

```sh
make OUT=output/experiment-2 all
make REPORT=budget-20af RESIDUAL_BUDGET_F=2e-17 fit
```

The second command reuses saved solves and creates separate collection, qualification and
fit reports. Scientific inputs or solver settings belong in the protobuf specification;
edit it and regenerate into a new directory. No target deletes previous evidence.
