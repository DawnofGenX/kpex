# PCB capacitance examples

The [via coupon](via/README.md) isolates a through connection. The
[masked board](board/README.md) adds a return plane, a neighbouring
net and floating copper. Both examples export geometry before solving.

## Solver resource controls

Before starting a field solve, use the existing resource guard to verify a
hard 5 GiB memory limit on the entire process tree and disabled swap.
Stop before solving if either condition cannot be verified.

Start with a coarse mesh and run one solve at a time with one thread.
Monitor process-tree memory and set a wall-clock deadline. Keep the scene,
deck, resource log and numerical report together, including any result
stopped by a limit.
