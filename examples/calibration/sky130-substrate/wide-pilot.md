# Resource check for the wide `met1` substrate study

**The order-three pilot stopped on the smallest wide plate.** The
[guard receipt](evidence/palace-wide-pilot/solve-resources.txt) records
a peak cgroup working set of `4635.2 MiB`, above the `4608 MiB` stop.
The process tree used up to `3459.3 MiB` of resident memory. These
measure different things. The working set includes other processes
in the same cgroup and excludes inactive file cache. The guard stopped
the run after `44.662 s`. Neither out-of-memory counter increased.

A separate order-two solve completed on the identical mesh.
The numerical study remains incomplete. Neither a finer solve nor the
other seven rectangles have been attempted. Check resource use again
on this geometry before expanding the study. A changed mesh or polynomial
order needs a new refinement series. Keep the physical stack, external
boundary conditions and acceptance criteria fixed.

## Inputs and run conditions

The [reproduction commands](README.md#wide-plate-study) use the
`16 × 16 µm` training plate on the nominal `sky130A` stack with the
generated `mesh-coarse` options. The physical stack margin was `24 µm` and the exterior
padding was `16 µm` with a grounded outer boundary. The target mesh size at conductor
edges was `0.6 µm` and the maximum mesh size was `6 µm`.
The [native problem](evidence/palace-wide-pilot/palace.json) had
`133,608` tetrahedra and `626,559` degrees of freedom at order three.

- `KPEX 0.15.0` at `c02f8968930810dbdddf439cad7874b1d3afa435` on Linux `aarch64`
- `kpex-plugin-palace 0.5.0`, `kpex-plugin-gmsh 0.4.0` and `Palace v0.19.0-541-gbe4b5d36`
- One job, one MPI rank and one solver thread with the process tree pinned to CPU 0
- Hard cgroup limit of `5 GiB` with swap disabled
- Early stops at `4096 MiB` process-tree RSS or `4608 MiB` cgroup working set
- Solver timeout of `900 s` and process-tree deadline of `1200 s`

Two earlier attempts stopped during thread monitoring. The first counted
all three OS threads as solver threads. The second did not recognize the
kernel's suffixed polling routine. In the final attempt the two additional
threads were asleep with zero CPU ticks across all 195 samples. The native
configuration and mesh were byte-identical across attempts.

| Input | SHA-256 |
| --- | --- |
| `wide-pilot-patterns.pb.json` | `7ab0a0f0a44d142cec99cfbfa9286a7fb1aafd06c3e4d5226c27cff072d490f0` |
| `options/mesh-coarse.pb.json` | `77353f6449791dc3b4043200d1acb0ee9f4404717020beee55b7f0b102513384` |
| `config.json` | `5191d9e4c02b1e98e5dad6ae599db1b034072ace4b13221d1236e6e2dd32e848` |
| `mesh.msh` | `19e09cdfee951206c8e4a638e53c9dbaba223280ce5e9fec8477d5b19d54af82` |

## Incomplete order-three measurements

The [native log](evidence/palace-wide-pilot/solver-log.txt) warns about
default `PMC`/`ZeroCharge` conditions for boundary attributes 1 and 2.
The [resolved configuration](evidence/palace-wide-pilot/config_resolved.json)
assigns these attributes to the two terminals and attribute 3 to ground.
Only one excitation reached the energy and flux files. For order three there is no complete
terminal matrix or collection to check the effect of this warning, compare
both directions or fit any coefficient. No partial value enters calibration.

## Order-two resource check

For a separate test, copy `options/mesh-coarse.pb.json`, change only
`polynomial_order` to `2`, and repeat the guarded command with the original
prepared manifest, the new options path and a fresh output directory.
The [input](evidence/palace-wide-pilot/order-2/calibration-input.pb.json)
used the same mesh bytes. With `189,236` degrees of freedom the
[solve](evidence/palace-wide-pilot/order-2/solve-resources.txt) completed
in `44.546 s` including export and collection. Peak process-tree RSS was
`1990.8 MiB` and peak cgroup working set was `3278.4 MiB`.

The same boundary warning appeared. Both terminals were excited. Repeating
`collect` on the saved outputs reproduced the collection byte for byte.
The retained native files support checking the coupling independently of
the guard. Terminal 1 is `subs` and terminal 2 is the `met1` plate `A`.
Each coupling is the negative Maxwell off-diagonal in aF.

| Charge ← excitation | Field energy | Enclosing-surface charge |
| --- | ---: | ---: |
| `subs` ← `A` | 9867.702055 | 9864.936370 |
| `A` ← `subs` | 9867.702055 | 9790.684847 |

The largest difference from field energy is `77.017 aF` against a
`197.354 aF` numerical allowance. This comparison checks the two derivations
on one mesh. It does not bound mesh error or establish the `10 aF` fit
budget. The formal workflow still requests order three.

Replay the two derivations from the saved energy, voltage and flux files
with the `Palace` plugin installed. No field solve runs in this test.

```sh
poetry run pytest tests/calibration/substrate_study_test.py -k wide_pilot
```
