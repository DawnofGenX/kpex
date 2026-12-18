#
# --------------------------------------------------------------------------------
# SPDX-FileCopyrightText: 2024-2026 Martin Jan Köhler and Harald Pretl
# Johannes Kepler University, Institute for Integrated Circuits.
#
# This file is part of KPEX
# (see https://github.com/iic-jku/kpex).
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>.
# SPDX-License-Identifier: GPL-3.0-or-later
# --------------------------------------------------------------------------------
#

"""Electrical components from finished planar copper and continuous through-plated walls."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
import math
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

import klayout.db as kdb

from kpex.klayout.native_coordinates import is_supported_native_coordinate

from .artwork import BoardArtwork
from .commands import GerberError
from .drills import drill_regions
from .net_evidence import flash_centers, ipc_pads, object_evidence


@dataclass(frozen=True)
class TerminalSeed:
    """An interior copper coordinate on a numbered foil, in the Gerber XY frame."""
    name: str
    layer: int
    x_mm: float
    y_mm: float


@dataclass(frozen=True)
class CopperComponent:
    name: str
    named: bool
    copper: Dict[int, kdb.Region]
    barrel: kdb.Region


@dataclass(frozen=True)
class BoardConnectivity:
    components: Tuple[CopperComponent, ...]
    bores: kdb.Region


class _Components:
    """One graph node per continuous piece of foil and per through wall."""

    def __init__(self):
        self.parents: List[int] = []
        self.shapes: Dict[int, kdb.Shapes] = defaultdict(kdb.Shapes)
        self.parts: List[Tuple[int, kdb.Polygon]] = []

    def add(self, layer: int, polygon: kdb.Polygon) -> int:
        node = len(self.parents)
        self.parents.append(node)
        self.parts.append((layer, polygon))
        self.shapes[layer].insert(polygon).set_property('node', node)
        return node

    def root(self, node: int) -> int:
        while node != self.parents[node]:
            self.parents[node] = self.parents[self.parents[node]]
            node = self.parents[node]
        return node

    def overlapping(self, layer: int, region: kdb.Region) -> Set[int]:
        return {shape.property('node') for shape in self.shapes[layer].each_touching(region.bbox())
                if not (region & kdb.Region(shape.polygon)).is_empty()}

    def at(self, layer: int, point: kdb.Point, where: str) -> int:
        hits = [shape for shape in self.shapes[layer].each_touching(kdb.Box(point, point))
                if shape.polygon.inside(point)]
        if len(hits) != 1 or any(edge.contains(point) for edge in hits[0].polygon.each_edge()):
            raise GerberError(f'{where}: expected one copper interior at layer {layer}, grid point {point}')
        return self.root(hits[0].property('node'))


def _polygon_order(poly: kdb.Polygon) -> Tuple[int, int, int, int, str]:
    box = poly.bbox()
    return box.left, box.bottom, box.right, box.top, poly.to_s()


def _finite_number(value: object) -> bool:
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _wall_geometry(plated: kdb.Region, nonplated: kdb.Region, board: BoardArtwork,
                   plating_um: Optional[float]) -> kdb.Region:
    if plated.is_empty():
        return kdb.Region()
    if plating_um is None:
        raise GerberError('Plated bores need an explicit wall thickness in µm')
    grid = Decimal(str(plating_um)) / Decimal(str(board.dbu_um))
    if grid != int(grid) or grid < 1 or not is_supported_native_coordinate(int(grid)):
        raise GerberError('Plating thickness must be representable on the artwork grid')
    # The XNC tool diameter specifies the finished opening. Copper grows outward
    # from that opening, including along the long sides of a routed slot.
    box = plated.bbox()
    if not all(is_supported_native_coordinate(int(v)) for v in
               (box.left - grid, box.bottom - grid, box.right + grid, box.top + grid)):
        raise GerberError('Plated wall extends outside the supported artwork grid')
    outer = plated.sized(int(grid))
    # A cutout already in the profile can lie inside the routed opening.
    # Only the surviving wall needs support from the laminate.
    walls = (outer - plated).merged()
    if not (walls - board.profile).is_empty():
        raise GerberError('Plated wall falls outside the board profile')
    if not outer.interacting(nonplated).is_empty():
        raise GerberError('Plated bore/wall touches a nonplated bore')
    return walls


def _ipc_names(path: Path, board: BoardArtwork, graph: _Components, plated: kdb.Region,
               nonplated: kdb.Region) -> Iterable[Tuple[int, str]]:
    copper_files = {int(f.function.split(',')[1][1:]): f for f in board.files if f.function.startswith('Copper,')}
    centers: Dict[int, Set[Tuple[int, int]]] = {}
    holes = {317: list(plated.each_merged()), 367: list(nonplated.each_merged())}
    for pad in ipc_pads(path, board.dbu_um):
        if pad.layer not in (0, 1, len(board.copper)):
            raise GerberError(f'{pad.where}: unsupported IPC pad access layer {pad.layer}')
        def aligned(x: int, y: int) -> bool:
            return max(abs(x - pad.point.x), abs(y - pad.point.y)) <= pad.tolerance
        if pad.kind == 327:
            if pad.layer not in (1, len(board.copper)):
                raise GerberError(f'{pad.where}: surface pad requires top or bottom access')
            if pad.layer not in centers:
                centers[pad.layer] = flash_centers(copper_files[pad.layer])
            matches = [(x, y) for x, y in centers[pad.layer] if aligned(x, y)]
            if len(matches) != 1:
                raise GerberError(f'{pad.where}: IPC pad does not match one registered Gerber flash centre')
            node = graph.at(pad.layer, kdb.Point(*matches[0]), pad.where)
        else:
            matches = [hole for hole in holes[pad.kind] if aligned(hole.bbox().center().x, hole.bbox().center().y)]
            if len(matches) != 1:
                raise GerberError(f'{pad.where}: IPC hole does not match one registered drill centre')
            if pad.kind == 367:
                if pad.name:
                    raise GerberError(f'{pad.where}: nonplated IPC hole carries a net name')
                continue
            # Find the one touching wall. The test point itself lies inside the air bore.
            nearby = graph.overlapping(0, kdb.Region(matches[0]).sized(1))
            if len(nearby) != 1:
                raise GerberError(f'{pad.where}: plated IPC pad has ambiguous wall ownership')
            node = graph.root(nearby.pop())
        if pad.name:
            yield node, pad.name


def reconstruct_nets(board: BoardArtwork, *, seeds: Iterable[TerminalSeed] = (),
                     plating_um: Optional[float] = None, drill_free: bool = False,
                     ipc356: Optional[Path] = None) -> BoardConnectivity:
    """Return conductor slices and barrel cross-sections on the artwork grid.

    A component's copper includes wall slices on each foil. Its barrel spans every
    dielectric gap. Bores are air throughout the stack. A missing drill inventory
    requires an explicit drill-free declaration. X2 and IPC/terminal evidence must
    agree with the physical connectivity; identical names never bridge an open.
    """
    if type(drill_free) is not bool:
        raise GerberError('drill_free must be a boolean')
    if plating_um is not None and (not _finite_number(plating_um) or plating_um <= 0):
        raise GerberError('Plating thickness must be finite and positive')
    seeds = tuple(seeds)
    for seed in seeds:
        if (not isinstance(seed, TerminalSeed) or not isinstance(seed.name, str) or not seed.name
                or seed.name.strip() != seed.name or type(seed.layer) is not int or seed.layer not in board.copper
                or not _finite_number(seed.x_mm) or not _finite_number(seed.y_mm)):
            raise GerberError(f'Invalid terminal seed {seed!r}')

    plated, nonplated = drill_regions(board, drill_free)
    walls = _wall_geometry(plated, nonplated, board, plating_um)
    bores = (plated | nonplated).merged()
    graph = _Components()
    for layer, copper in sorted(board.copper.items()):
        region = (copper - bores) | walls
        # A shared edge connects foil, whereas a single kissing vertex has no width.
        for poly in sorted(region.merged(True, 0).each(), key=_polygon_order):
            graph.add(layer, poly)
    for polygon in sorted(walls.each_merged(), key=_polygon_order):
        node = graph.add(0, polygon)
        wall = kdb.Region(polygon)
        for layer in board.copper:
            contacts = graph.overlapping(layer, wall)
            if len(contacts) != 1:
                raise GerberError(f'A plated wall has ambiguous geometry on foil {layer} at {polygon.bbox()}')
            graph.parents[graph.root(contacts.pop())] = graph.root(node)

    names: Dict[int, Set[str]] = defaultdict(set)
    for layer, name, evidence in object_evidence(board):
        # Layer zero represents the wall at the rim of a finished plated
        # opening. Foil evidence instead belongs to the copper left after drilling.
        contact = evidence - bores if layer else (evidence & plated).sized(1)
        for node in graph.overlapping(layer, contact):
            names[graph.root(node)].add(name)
    for seed in seeds:
        xy = [round(Decimal(str(v)) * 1000 / Decimal(str(board.dbu_um))) for v in (seed.x_mm, seed.y_mm)]
        if not all(is_supported_native_coordinate(v) for v in xy):
            raise GerberError(f'Terminal seed {seed.name!r} is outside the artwork coordinate range')
        node = graph.at(seed.layer, kdb.Point(*xy), f'Terminal {seed.name!r}')
        names[node].add(seed.name)
    if ipc356 is not None:
        for node, name in _ipc_names(ipc356, board, graph, plated, nonplated):
            names[node].add(name)

    by_name: Dict[str, int] = {}
    for node, values in names.items():
        if len(values) != 1:
            raise GerberError(f'Conflicting net names on one copper component: {sorted(values)}')
        name = next(iter(values))
        if name in by_name:
            raise GerberError(f'Disconnected copper components bear the same expected net name {name!r}')
        by_name[name] = node

    groups: Dict[int, Dict[int, kdb.Region]] = {}
    for node, (layer, polygon) in enumerate(graph.parts):
        layers = groups.setdefault(graph.root(node), {})
        layers.setdefault(layer, kdb.Region()).insert(polygon)
    components = []
    next_id = 1
    for root, layers in groups.items():
        named = root in names
        if named:
            name = next(iter(names[root]))
        else:
            while f'unnamed-{next_id}' in by_name:
                next_id += 1
            name = f'unnamed-{next_id}'
            next_id += 1
        barrel = layers.pop(0, kdb.Region())
        components.append(CopperComponent(name, named, layers, barrel))
    return BoardConnectivity(tuple(components), bores)
