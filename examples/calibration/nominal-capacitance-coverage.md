# Nominal capacitance row inventory

The [first calibration milestone](https://github.com/iic-jku/kpex/issues/517)
targets five of the 211 shipped `sky130A` rows. For [#746](https://github.com/iic-jku/kpex/issues/746)
that leaves **72 more rows with regular interconnect profiles**, 49 that
require a capacitor plate and 85 that lack a supported metal binding.
Qualification, fit acceptance and production accuracy each need separate
evidence.

## What the pilot targets

Count each [table key](../../protos/kpex/tech/process_parasitics.proto) once
per family and PDK. Substrate area and perimeter share a key. So do the
sidewall numerator and signed separation offset. The two fringe directions
have separate keys even when fitted together.

| Family | [Pilot target](https://github.com/iic-jku/kpex/issues/684) | More regular rows | Plate required | Missing metal binding | Shipped |
| --- | --- | ---: | ---: | ---: | ---: |
| Substrate | `met1` | 6 | 2 | 0 | 9 |
| Overlap | `met2` above `met1` | 20 | 15 | 43 | 79 |
| Sidewall | `met1` | 6 | 2 | 0 | 9 |
| Directional fringe | `met1` → `met2` and `met2` → `met1` | 40 | 30 | 42 | 114 |

The pilot binds `met1` and `met2` to their namesake process profiles.
Reusing the overlap coefficient as a fixed fringe input adds no target.
The 72 remaining regular rows cover six other layers for substrate and
sidewall studies, plus 20 more pairs. For each pair, establish the
overlap input before fitting both fringe directions together.

## Reconstructing the keys

Each layer in the second column has a substrate row and a sidewall row.
Each pair in that column has one overlap row keyed by **top, bottom**
and two directional fringe rows keyed by **edge, receiver**.

| PDK | Layers from bottom to top | Well keys | Diffusion and tap keys |
| --- | --- | --- | --- |
| [`sky130A`](../../scripts/gen_tech_pb/sky130A.py) | `poly`, `li1`, `met1`, `met2`, `met3`, `capm`, `met4`, `capm2`, `met5` | `nwell`, `pwell` | `nsdm`, `psdm`, `tap` |
| [`gf180mcuD`](../../scripts/gen_tech_pb/gf180mcuD.py) | `Poly2`, `Metal1`, `Metal2`, `Metal3`, `Metal4`, `FuseTop`, `Metal5` | `Nwell`, `LVPWELL` | `Nplus`, `Pplus`, `COMP` |
| [`ihp-sg13g2`](../../scripts/gen_tech_pb/ihp_sg13.py) | `GatPoly`, `Metal1`, `Metal2`, `Metal3`, `Metal4`, `Metal5`, `MIM`, `TopMetal1`, `TopMetal2` | `NWell`, `PWell` | `nSD`, `pSD`, `Activ` |
| [`ihp-sg13cmos5l`](../../scripts/gen_tech_pb/ihp_sg13.py) | `GatPoly`, `Metal1`, `Metal2`, `Metal3`, `Metal4`, `TopMetal1` | `NWell`, `PWell` | `nSD`, `pSD`, `Activ` |

The remaining rows follow three rules.

- Each listed layer has an overlap and an outgoing fringe row to each well key
- All except the lowest listed layer also have both rows to each diffusion and tap key
- `sky130A` adds one overlap row for `pwell` above `dnwell`

The current [preparation](../../kpex/calibration/prepare.py) accepts metal
profiles only. A diffusion or tap profile in the physical stack does not
satisfy that requirement. The tables also omit the reverse fringe
directions for these receivers. The [fringe fit](../../kpex/calibration/fringe_report.py)
requires both. Extending these studies needs a physical representation
of the well, diffusion or tap, including its terminal and reference
potentials. The fit also needs an explicit treatment of the absent
direction. A missing row does not imply zero coupling.

## Choosing physical profiles

A selectable row has an explicit mapping from every canonical layer to an
available metal profile. [`validate_coefficient_rows`](../../kpex/calibration/coefficient_bindings.py)
checks those bindings against the LVS-computed layers and the process stack.
A regular row has at least one such choice using only `KIND_REGULAR` LVS
layers. Plate rows below are the additional selectable rows requiring a
MIM top plate. Missing metal bindings take precedence in the counts.

| PDK | Regular | Plate required | Missing metal binding | Shipped | Selectable rows with multiple profile choices |
| --- | ---: | ---: | ---: | ---: | ---: |
| `sky130A` | 77 | 49 | 85 | 211 | 49 |
| `gf180mcuD` | 57 | 20 | 64 | 141 | 20 |
| `ihp-sg13g2` | 100 | 26 | 84 | 210 | 26 |
| `ihp-sg13cmos5l` | 57 | 0 | 54 | 111 | 0 |

The last column overlaps the first two. It counts every selectable row
touching a split bottom layer. For example, `met4` above `met3` has four
profile combinations for one canonical overlap key. Record each profile
used. Before replacing a shared coefficient, check that the fit also
applies to the other combinations.

| PDK | Canonical bottom | Regular profile | Bottom under MIM | Canonical top → profile |
| --- | --- | --- | --- | --- |
| `sky130A` | `met3` | `met3_ncap` | `met3_cap` | `capm` → `capm` |
| `sky130A` | `met4` | `met4_ncap` | `met4_cap` | `capm2` → `capm2` |
| `gf180mcuD` | `Metal4` | `metal4_n_cap` | `metal4_cap` | `FuseTop` → `FuseTop` |
| `ihp-sg13g2` | `Metal5` | `metal5_n_cap` | `metal5_cap` | `MIM` → `cmim_top` |

All other layers in the height order use their canonical name as the process profile.
Several LVS names may select one profile. The [MIM table builder](../../scripts/gen_tech_pb/tech_builder.py#L324-L374)
derives plate-to-plate terms from device data and copies other couplings
from the bottom plate. It explicitly sets the top plate's substrate
perimeter term and fringe to layers below the bottom plate to zero,
assuming shielding. Check the actual plate geometry and shielding before
proposing an independent fit.

<details>
<summary>Reproduce the inventory using the generated nominal catalogs</summary>

Run from the repository root in the project environment. The counts
include zero-valued rows. The last line per PDK gives the five counts
in the profile selection table and then the number of cases. Count one
substrate and one wire case per profile, plus one plate and one fringe
case per profile pair on distinct canonical layers. The snippet counts
these cases without preparing or solving them.

```sh
./gen_tech_pb.sh
poetry run python - <<'PY'
from collections import defaultdict
from itertools import combinations, product
from kpex.pdk_config import PDK
from kpex.tech_info import TechInfo
from kpex_protobuf.kpex.tech.tech_pb2 import ComputedLayerInfo

for pdk in PDK:
    tech = TechInfo.from_catalog(pdk.config.tech_catalog_path, None, scenario_id='nominal')
    tables = tech.tech.process_parasitics.capacitance
    metals = {layer.name: layer.metal_layer for layer in tech.process_metal_layers
              if not layer.metal_layer.physical_geometry_unavailable}
    profiles = defaultdict(set)
    regular = set()
    for layer in tech.tech.lvs_computed_layers:
        profile = tech.process_layer_name_by_lvs_layer_name.get(layer.layer_info.name)
        if profile in metals and layer.original_layer_name in tech.layer_info_by_name:
            profiles[layer.original_layer_name].add(profile)
            if layer.kind == ComputedLayerInfo.KIND_REGULAR:
                regular.add(layer.original_layer_name)
    heights = {}
    for key, names in profiles.items():
        heights[key], = {metals[name].z for name in names}
    layers = sorted(profiles, key=heights.get)
    overlaps = {(r.top_layer_name, r.bottom_layer_name) for r in tables.overlaps}
    fringe = {(r.in_layer_name, r.out_layer_name) for r in tables.sideoverlaps}
    wells = {b for a, b in overlaps if a == layers[0]}
    receivers = {b for a, b in overlaps if a == layers[-1]} - profiles.keys()
    down = set(product(layers[:1], wells)) | set(product(layers[1:], receivers))
    pairs = {(top, bottom) for bottom, top in combinations(layers, 2)}
    extra = {(a, b) for a, b in overlaps if a not in profiles}
    assert overlaps == pairs | down | extra
    assert fringe == pairs | {(b, a) for a, b in pairs} | down
    assert {r.layer_name for r in tables.substrates} == profiles.keys()
    assert {r.layer_name for r in tables.sidewalls} == profiles.keys()
    print(pdk, layers, wells, receivers - wells, extra, profiles.keys() - regular)
    print({k: v for k, v in profiles.items() if v != {k}})
    singles = sum(map(len, profiles.values()))
    doubles = sum(len(profiles[a]) * len(profiles[b]) for a, b in pairs)
    multiple = {k for k in profiles if len(profiles[k]) > 1}
    choices = 2 * len(multiple) + 3 * sum(bool(multiple.intersection(pair)) for pair in pairs)
    ordinary, selectable = (2 * n + 3 * n * (n - 1) // 2 for n in (len(regular), len(layers)))
    total = 2 * len(layers) + len(overlaps) + len(fringe)
    print(ordinary, selectable - ordinary, total - selectable, total, choices, 2 * (singles + doubles))
PY
```

In a separate check at `c02f8968`, all 348 cases passed preparation
with `0.0001 µm` grid, `16 µm` margin, `HALO_NORMALIZED`,
`1 × 4 µm` conductors, `1 µm` wire gap, and a `0.5 µm` fringe receiver at
`−0.25 µm` offset. The preparation counts were 128 for `sky130A`, 70 for
`gf180mcuD`, 108 for `ihp-sg13g2` and 42 for `ihp-sg13cmos5l`.
The check used ideal rectangles and required no solver. A real device
layout can impose additional restrictions.

</details>
