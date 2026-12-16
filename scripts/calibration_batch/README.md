# Running calibration workflows in Docker

Use this bundle to run existing `CalibrationWorkflowSpecification` inputs on a
Linux server or a Mac with Docker Desktop. The launcher selects native
`linux/amd64` or `linux/arm64` from the daemon. Both use the pinned image's
`Gmsh` binding and the native `Palace` binary. Keep each refinement series on the same host and image.
Place the extracted directory on persistent, user-writable storage. A RAM-backed
`/tmp` consumes the memory needed for the solves.

## On the compute host

Extract into an empty directory. Use a local Docker daemon, Bash, `tar`, `gzip`,
`awk` and either `shasum` or `sha256sum`. No host Python,
KPEX installation, scheduler or access to the source repository is required.

```bash
cd calibration-batch
./batch build
./batch preflight
./batch pilot
./batch run
./batch pack
```

- `build` fetches the pinned `IIC-OSIC-TOOLS` image and installs the supplied wheels and Python dependencies. It requires network access and checks for 48 GiB free on the Docker filesystem before starting, or 18 GiB with the base image cached. On macOS, set `DOCKER_DISK` if you moved `Docker.raw` from its default location. Keep the resulting image and `.batch-image` for retries
- `preflight` verifies the bundle checksums, solver identity, workflow, existing evidence and resource controls. It lists counts without solving. Inspect `results/<name>/attempts/preflight-*/resources.txt` for the effective limits
- `pilot` runs the first coarse task of each fresh workflow, serially. Check its `resources.txt` and `worker.log` under `results/<name>/evidence/completed/` before scaling up
- `run` performs preflight again, finishes the pilot if needed, runs the remaining tasks and attempts qualification and fitting. Use a persistent terminal session for long runs
- `analyze` repeats qualification and fitting on complete evidence without launching a field solve. Each invocation writes a fresh report directory under `results/<name>/attempts/analyze-*/`
- `pack` writes `results.tar.gz` and `results.tar.gz.sha256` in a fresh directory, including incomplete attempts. Return both files even when a run stops. Use `./batch pack /path/to/other/volume` if space is low. Verify with `sha256sum -c results.tar.gz.sha256` or `shasum -a 256 -c results.tar.gz.sha256` before extraction

## Resources and recovery

Start with `./batch pilot`. The launcher reads CPU topology, available memory
and free space inside Docker. It also checks the host storage for both Docker
and the extracted bundle.

- Linux selects up to eight workers, one per physical core, allowing 5 GiB per worker plus 12 GiB free at startup. Both a 16-core host with 120 GiB available and a 128-core host with 512 GiB available select eight workers
- Docker Desktop uses one worker and requires 6 GiB available inside the Linux VM. It checks the Mac's free space on the volume holding `Docker.raw` separately
- Use `./batch run --workers 2` to choose a smaller pool. Requests above the detected limit fail before a solve

The first coarse solve runs alone. Workers then process different geometries
in parallel, starting each geometry with its coarsest mesh. Each task has a
network-disabled container with one CPU, `jobs=1` and `threads_per_job=1`.
Fewer geometries than workers leave some cores idle.

The launcher requests `--cgroupns=private` for every guarded worker. This
makes the worker's own cgroup appear as `/` in `/proc/<pid>/cgroup`.
On `cgroup v1`, [Linux 4.18](https://github.com/torvalds/linux/blob/v4.18/kernel/cgroup/cgroup.c#L5127-L5147)
reports `/` for an exiting process. With the host namespace that can look
like a change of membership during shutdown. The supervisor still stops
the worker on a mismatch.

Each task container has a 5 GiB hard memory limit for its entire process tree.
The workflow's `memory_limit_bytes` bounds that cap per container. A smaller
maximum fails preflight. Eight concurrent containers can use up to 40 GiB
in total. The supervisor samples process-tree RSS and the cgroup working set
every 200 ms, with stops above 4 GiB and 4.5 GiB respectively.

The solver keeps its declared `solver_timeout_seconds`. The supervisor gives
the whole solve task another 300 seconds for preparation and collection.
For example, the length workflow allows 1,800 seconds for the solver and
2,100 seconds for the task. Preflight and analysis each have a separate
1,200-second deadline. Each attempt records its deadline in `resources.txt`.

The output filesystem must have at least 12 GiB free at startup and
10 GiB during work. On shared storage also check
your personal quota, which may be lower than the filesystem's free space.

- On `cgroup v2`, `memory.swap.max` must be zero
- On `cgroup v1`, the memory and combined memory-plus-swap caps must match, `memory.swappiness` must be zero and the worker must report zero swap use before, during and after execution. The guard stops on the first nonzero sample or missing accounting. Host swap may be enabled. [Global reclaim](https://docs.kernel.org/admin-guide/cgroup-v1/memory.html) can still cause swapping between samples

The launcher locks the directory for one operation at a time. After a host
crash, confirm no workers remain before removing an abandoned `.batch.lock`
with `rmdir .batch.lock`.

If a solve stops, other active workers may finish. The dispatcher stops
launching tasks. Inspect the failed attempt and rerun the same `run` command.
A clean final resource check is required to publish a completed collection.
Retries retain previous failures, verify nested artifact hashes and skip
completed tasks. Changed inputs, image, architecture or kernel release require
a fresh output directory. Move the entire `results` directory aside first.

A nonzero analysis exit can mean numerical qualification or the fit failed.
Read the preserved report and log before deciding what to repeat. Completion
of the solves alone does not establish convergence or validate coefficients.
The study at `results/<name>/evidence/study.pb.json` uses relative paths to
self-contained collections. Keep them together for offline replay.

## Building another bundle from source

Build the KPEX wheel with generated technology data, and the matching
`kpex-plugin-gmsh` and `kpex-plugin-palace` wheels. Use a clean wheel
directory with one version of each. From the KPEX checkout, run

```bash
python3 scripts/calibration_batch/bundle.py /path/to/wheels studies.tar.gz \
    examples/calibration/length/workflow.pb.json
```

Pass additional workflow paths with unique filenames to run several studies
in sequence. Each name before `.pb.json` must start with an ASCII letter or
digit and contain at most 64 letters, digits, underscores or hyphens.
