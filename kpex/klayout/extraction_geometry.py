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

"""
The extraction geometry of an extraction context (see kpex.common.extraction_geometry),
and the layer regions that the capacitance extraction of the 2.5D engine takes from a geometry
"""

from __future__ import annotations

from collections import Counter
from functools import cached_property
import hashlib
from typing import Dict, Final, Iterable, List, Optional, Sequence, Tuple

import klayout.db as kdb

from ..common.artifacts import ArtifactError
from ..common.connectivity_snapshot import validate_connectivity_snapshot
from ..common.extraction_geometry import EXTRACTION_GEOMETRY_SCHEMA_VERSION, validate_extraction_geometry
from ..tech_info import TechInfo
from ..types import GDSPair, LVSLayerName, NetName
from ..version import __version__
from .connectivity_snapshot import ConnectivityNetlist, connectivity_netlist, export_connectivity_snapshot
from .lvsdb_extractor import (
    KLayoutExtractionContext, LVSDBError, extracted_lvs_layer_names, layer_region, net_polygons,
)
from kpex_protobuf.kpex.connectivity.connectivity_snapshot_pb2 import Circuit, ConnectivitySnapshot, DeviceClass
from kpex_protobuf.kpex.geometry.planar_shapes_pb2 import Point2D, Polygon2D
from kpex_protobuf.kpex.layout.extraction_geometry_pb2 import ExtractionGeometry

# NOTE: the position of the gate among the terminals of a MOSFET, which its type fixes (see DeviceClass.Type)
MOSFET_GATE_TERMINAL_INDEX: Final[int] = 1

# NOTE: a point of a ring, in grid units
GridPoint = Tuple[int, int]

# NOTE: KLayout's integer coordinates are 32 bits
KLAYOUT_COORDINATE_MIN: Final[int] = -2 ** 31
KLAYOUT_COORDINATE_MAX: Final[int] = 2 ** 31 - 1


def export_extraction_geometry(pex_context: KLayoutExtractionContext,
                               snapshot: ConnectivitySnapshot,
                               snapshot_sha256: str,
                               kpex_version: str) -> ExtractionGeometry:
    """
    :param pex_context: as prepared for the extraction (see KLayoutExtractionContext.prepare_extraction)
    :param snapshot: of its netlist (see export_connectivity_snapshot), whose IDs the geometry refers to
    :param snapshot_sha256: the digest of the bytes of the snapshot
    :return: the shapes of the nets on each LVS layer that has shapes, as the context has them,
             and of the device terminals that are connected
    :raise LVSDBError: for a layout without shapes, or an LVS database inconsistent with its netlist
    """
    lvsdb = pex_context.lvsdb
    bounds = pex_context.top_cell_bbox()
    if bounds.empty():
        raise LVSDBError(f"The layout of {pex_context.annotated_top_cell.name} has no shapes to extract")
    geometry = ExtractionGeometry(
        schema_version=EXTRACTION_GEOMETRY_SCHEMA_VERSION,
        kpex_version=kpex_version,
        connectivity_snapshot_sha256=snapshot_sha256,
        database_unit_um=pex_context.dbu,
        device_modeling=ExtractionGeometry.BLACK_BOX if pex_context.blackbox_devices else ExtractionGeometry.WHITE_BOX,
    )
    geometry.layout_bounds.lower_left.x, geometry.layout_bounds.lower_left.y = bounds.left, bounds.bottom
    geometry.layout_bounds.upper_right.x, geometry.layout_bounds.upper_right.y = bounds.right, bounds.top

    top_circuit = _top_circuit(snapshot)
    net_ids = {net.name: net.id for net in top_circuit.nets}

    lvs_layer_names = {index: lvsdb.layer_name(index) for index in lvsdb.layer_indexes()}
    if len(set(lvs_layer_names.values())) != len(lvs_layer_names):
        raise LVSDBError(f"The LVS database has layers of the same name: {sorted(lvs_layer_names.values())}")

    polygons_by_net_by_index: Dict[int, Dict[NetName, List[kdb.Polygon]]] = {}
    for index in lvs_layer_names:
        annotated_index = pex_context.layer_index_map.get(index, None)
        if annotated_index is None:
            continue
        region = kdb.Region(pex_context.annotated_layout.top_cell().begin_shapes_rec(annotated_index))
        region.enable_properties()
        polygons_by_net: Dict[NetName, List[kdb.Polygon]] = {}
        for net_name, polygon in net_polygons(region):
            pieces = simple_polygons(polygon)
            if pieces:
                polygons_by_net.setdefault(net_name, []).extend(pieces)
        if polygons_by_net:
            polygons_by_net_by_index[index] = polygons_by_net

    polygons_by_index_by_terminal: Dict[Tuple[int, int], Dict[int, List[kdb.Polygon]]] = {}
    for device in pex_context.top_circuit.each_device():
        if device.device_abstract is None:
            continue  # NOTE: created by the LVS script, not extracted, so without shapes (see devices_by_name)
        for terminal_index, terminal in enumerate(device.device_class().terminal_definitions()):
            polygons_by_index: Dict[int, List[kdb.Polygon]] = {}
            for reference in pex_context.terminal_refs[(device.id(), terminal.id())]:
                for index, shapes in pex_context.shapes_of_terminal(device, reference).items():
                    pieces = [piece for polygon in shapes.each() for piece in simple_polygons(polygon)]
                    if pieces:
                        polygons_by_index.setdefault(index, []).extend(pieces)
            if polygons_by_index:
                polygons_by_index_by_terminal[(device.id(), terminal_index)] = polygons_by_index

    terminal_indexes = {index for polygons_by_index in polygons_by_index_by_terminal.values()
                        for index in polygons_by_index}
    layer_ids: Dict[int, int] = {}
    for index, lvs_layer_name in lvs_layer_names.items():
        if index not in polygons_by_net_by_index and index not in terminal_indexes:
            continue
        layer = geometry.layers.add(id=len(layer_ids) + 1, lvs_layer_name=lvs_layer_name)
        layer_ids[index] = layer.id
        for net_name, polygons in polygons_by_net_by_index.get(index, {}).items():
            net_id = net_ids.get(net_name)
            if net_id is None:
                raise LVSDBError(f"The shapes of net '{net_name}' on LVS layer '{lvs_layer_name}' "
                                 f"belong to no net of the connectivity snapshot")
            layer.net_shapes.add(net_id=net_id, polygons=[polygon_message(polygon) for polygon in polygons])

    for (device_id, terminal_index), polygons_by_index in polygons_by_index_by_terminal.items():
        for index, polygons in sorted(polygons_by_index.items(), key=lambda item: layer_ids[item[0]]):
            geometry.terminal_regions.add(device_id=device_id, terminal_index=terminal_index,
                                          layer_id=layer_ids[index],
                                          polygons=[polygon_message(polygon) for polygon in polygons])
    return geometry


def geometry_and_connectivity(pex_context: KLayoutExtractionContext,
                              tech: TechInfo) -> Tuple[ExtractionGeometryRegions, ConnectivityNetlist]:
    """
    The geometry and the netlist of a context for an extraction that saves neither (e.g. of calibration patterns),
    exported and checked as an extraction run saves them (see KpexCLI.run_kpex_2_5d_engine)

    :param pex_context: as prepared for the extraction (see KLayoutExtractionContext.prepare_extraction)
    """
    snapshot = export_connectivity_snapshot(netlist=pex_context.lvsdb.netlist(),
                                            top_cell_name=pex_context.annotated_top_cell.name,
                                            substrate_net_name=pex_context.substrate_net_name,
                                            schematic_device_names=pex_context.schematic_names.device_names,
                                            kpex_version=__version__)
    validate_connectivity_snapshot(snapshot)
    # NOTE: of the bytes that a run would save in binary protobuf
    snapshot_sha256 = hashlib.sha256(snapshot.SerializeToString(deterministic=True)).hexdigest()
    geometry = export_extraction_geometry(pex_context, snapshot, snapshot_sha256, __version__)
    validate_extraction_geometry(geometry, snapshot, snapshot_sha256)
    return ExtractionGeometryRegions(geometry, snapshot, tech), connectivity_netlist(snapshot)


def simple_polygons(polygon: kdb.Polygon) -> List[kdb.Polygon]:
    """
    :param polygon: as the layout has it, e.g. with its holes as cutlines of its outer ring, which retrace them
    :return: polygons that divide its area, of its points only, each with rings as Polygon2D requires them: simple,
             with holes strictly inside the outer ring, which touch no other ring (see planar_shapes.proto)
    :raise LVSDBError: for a polygon whose rings touch, where no edge between its points divides it
    """
    if polygon.is_box():
        return [polygon] if polygon.area() > 0 else []
    pieces = []
    # NOTE: with min_coherence, parts of the polygon that touch at a point become polygons of their own. A hole
    #       that touches the outer ring, or another hole, at a point becomes one ring with it, which passes the point
    #       twice: such a polygon is divided by its own points, without the operations of KLayout
    for merged in kdb.Region(polygon).merged(True, 0).each():
        rings = [[(point.x, point.y) for point in merged.each_point_hull()],
                 *([(point.x, point.y) for point in merged.each_point_hole(hole)] for hole in range(merged.holes()))]
        if len(set().union(*rings)) == sum(map(len, rings)):
            pieces.append(merged)
            continue
        divided = [exact_polygon([kdb.Point(*point) for point in part[0]],
                                 ([kdb.Point(*point) for point in hole] for hole in part[1:]))
                   for part in _divided_at_repeated_points(rings)]
        # NOTE: exact by construction, checked as polygons like these are rare: the sum of the areas of the parts is
        #       that of the polygon if they do not overlap, and that of their union if they leave no gap
        area2 = merged.area2()
        if sum(part.area2() for part in divided) != area2 or \
                sum(part.area2() for part in kdb.Region(divided).merged().each()) != area2 or \
                not (kdb.Region(divided) ^ kdb.Region(merged)).is_empty():
            raise LVSDBError(f'Dividing the polygon in {merged.bbox()} where its rings touch would change its area')
        pieces.extend(divided)
    return pieces


def _divided_at_repeated_points(rings: List[List[GridPoint]]) -> List[List[List[GridPoint]]]:
    """
    :param rings: of a merged polygon, the outer ring first, as KLayout orients them: the polygon lies to the right
                  of their edges
    :return: the rings of the parts of the polygon, none passing a point twice
    """
    pending, parts = [rings], []
    while pending:
        current = pending.pop(0)
        divided = _divided_at_repeated_point(current)
        if divided is None:
            parts.append(current)
        else:
            pending[:0] = divided
    return parts


def _divided_at_repeated_point(rings: List[List[GridPoint]]) -> Optional[List[List[List[GridPoint]]]]:
    """
    Divides a polygon at a point that one of its rings passes twice, along an edge between a point of the ring
    that lies between these passes, and one that lies beyond, as the shortest edge of these that lies within the
    polygon and meets no point or edge of it in between. Each part of the ring then passes the point once.
    Divided so, an outer ring becomes the outer rings of two polygons. A hole becomes a hole, and the outer ring
    of a polygon of the area between the holes that touched.

    :return: the rings of the parts of the polygon, or None if its rings pass each point once
    """
    passes = Counter(point for ring in rings for point in ring)
    touching = [point for point, count in passes.items() if count > 1]
    if not touching:
        return None
    edges = [(ring[corner - 1], ring[corner]) for ring in rings for corner in range(len(ring))]
    for index, ring in enumerate(rings):
        first_pass: Dict[GridPoint, int] = {}
        for position, point in enumerate(ring):
            if passes[point] < 2:
                continue
            if point not in first_pass:
                first_pass[point] = position
                continue
            within = range(first_pass[point] + 1, position)
            beyond = [*range(position + 1, len(ring)), *range(first_pass[point])]
            chords = sorted(((start, end) for start in within for end in beyond
                             if passes[ring[start]] == 1 and passes[ring[end]] == 1),
                            key=lambda chord: (_continues_an_edge(ring, *chord),
                                               _dot(_offset(ring[chord[0]], ring[chord[1]]),
                                                    _offset(ring[chord[0]], ring[chord[1]]))))
            for start, end in chords:
                if _enters(ring, start, ring[end]) and _sees(ring[start], ring[end], edges):
                    return _divided_along(rings, index, start, end)
    raise LVSDBError(f'Cannot divide the polygon where its rings touch at {touching[0]}: no edge between its points '
                     f'lies within it')


def _divided_along(rings: List[List[GridPoint]], index: int, start: int, end: int) -> List[List[List[GridPoint]]]:
    """
    :return: the rings of the parts of the polygon, divided along the edge between the points of a ring
    """
    ring = rings[index]
    first, second = (ring[start:end + 1] if start < end else ring[start:] + ring[:end + 1],
                     ring[end:start + 1] if end < start else ring[end:] + ring[:start + 1])
    others = [hole for other, hole in enumerate(rings[1:], 1) if other != index]
    if index == 0:
        if _area2(first) >= 0 or _area2(second) >= 0:
            raise LVSDBError(f'Cannot divide the polygon along {ring[start]}, {ring[end]} of its outer ring')
        return [[first, *(hole for hole in others if _inside(hole[0], first))],
                [second, *(hole for hole in others if not _inside(hole[0], first))]]
    # NOTE: of a hole, one part encloses the area between the holes that touched, as an outer ring, which
    #       KLayout orients clockwise, and the other these holes and that area
    pocket, hole = (first, second) if _area2(first) < 0 else (second, first)
    if _area2(pocket) >= 0 or _area2(hole) <= 0:
        raise LVSDBError(f'Cannot divide the polygon along {ring[start]}, {ring[end]} of its hole')
    return [[rings[0], *(other for other in others if not _inside(other[0], pocket)), hole],
            [pocket, *(other for other in others if _inside(other[0], pocket))]]


def _continues_an_edge(ring: List[GridPoint], start: int, end: int) -> bool:
    """
    :return: whether the edge between the points of the ring continues an edge of the ring at either end, in a line.
             A part then has a point on the line through its neighbors, which KLayout leaves out of the polygons it
             passes to complex_op, so that it lies on an edge of the other part, and their merge there can fill a gap
             narrower than a grid unit (e.g. a part of an oblique hole)
    """
    for position, other in ((start, end), (end, start)):
        direction = _offset(ring[position], ring[other])
        for neighbor in (ring[position - 1], ring[(position + 1) % len(ring)]):
            if _cross(direction, _offset(ring[position], neighbor)) == 0:
                return True
    return False


def _enters(ring: List[GridPoint], position: int, target: GridPoint) -> bool:
    """
    :return: whether the direction from a point of the ring to the target lies strictly within the angle that the
             polygon has there, clockwise from the edge after the point to that before it
    """
    point = ring[position]
    after, before = _offset(point, ring[(position + 1) % len(ring)]), _offset(point, ring[position - 1])
    direction = _offset(point, target)
    if _cross(after, before) < 0:
        return _cross(after, direction) < 0 and _cross(direction, before) < 0
    return not (_cross(before, direction) <= 0 and _cross(direction, after) <= 0)


def _inside(point: GridPoint, ring: List[GridPoint]) -> bool:
    """
    :return: whether a point, which lies on none of its edges, lies within the ring
    """
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > point[1]) != (y2 > point[1]):
            side = _cross((x2 - x1, y2 - y1), (point[0] - x1, point[1] - y1))
            if (side > 0) == (y2 > y1):
                inside = not inside
    return inside


def _area2(ring: List[GridPoint]) -> int:
    """
    :return: twice the area of the ring, negative if it runs clockwise
    """
    return sum(_cross(first, second) for first, second in zip(ring, ring[1:] + ring[:1]))


def _sees(start: GridPoint, end: GridPoint, edges: Sequence[Tuple[GridPoint, GridPoint]]) -> bool:
    """
    :return: whether no edge crosses the segment between the points, and no point of an edge lies between them
    """
    direction = _offset(start, end)
    for first, second in edges:
        for point in (first, second):
            offset = _offset(start, point)
            if _cross(direction, offset) == 0 and 0 < _dot(direction, offset) < _dot(direction, direction):
                return False
        edge = _offset(first, second)
        if _cross(direction, _offset(start, first)) * _cross(direction, _offset(start, second)) < 0 and \
                _cross(edge, _offset(first, start)) * _cross(edge, _offset(first, end)) < 0:
            return False
    return True


def _offset(start: GridPoint, end: GridPoint) -> GridPoint:
    return end[0] - start[0], end[1] - start[1]


def _cross(first: GridPoint, second: GridPoint) -> int:
    """
    :return: positive if the second vector turns counterclockwise from the first, negative if clockwise
    """
    return first[0] * second[1] - first[1] * second[0]


def _dot(first: GridPoint, second: GridPoint) -> int:
    return first[0] * second[0] + first[1] * second[1]


def polygon_message(polygon: kdb.Polygon) -> Polygon2D:
    message = Polygon2D()
    message.outer.points.extend(Point2D(x=point.x, y=point.y) for point in polygon.each_point_hull())
    for hole in range(polygon.holes()):
        message.holes.add().points.extend(Point2D(x=point.x, y=point.y) for point in polygon.each_point_hole(hole))
    return message


def klayout_point(point: Point2D, what: str) -> kdb.Point:
    """
    :param what: whose point it is, for the message of the error
    :raise ArtifactError: for a coordinate that KLayout can't represent
    """
    if not (KLAYOUT_COORDINATE_MIN <= point.x <= KLAYOUT_COORDINATE_MAX and
            KLAYOUT_COORDINATE_MIN <= point.y <= KLAYOUT_COORDINATE_MAX):
        raise ArtifactError(f"{what} has the point ({point.x}, {point.y}), outside the coordinates of KLayout, "
                            f"{KLAYOUT_COORDINATE_MIN} to {KLAYOUT_COORDINATE_MAX}")
    return kdb.Point(point.x, point.y)


def klayout_polygon(message: Polygon2D, what: str) -> kdb.Polygon:
    """
    :param what: whose polygon it is, for the message of the error
    :raise ArtifactError: for a coordinate that KLayout can't represent
    """
    def points(ring_points: Iterable[Point2D]) -> List[kdb.Point]:
        return [klayout_point(point, f"A polygon of {what}") for point in ring_points]

    return exact_polygon(points(message.outer.points), (points(hole.points) for hole in message.holes))


def exact_polygon(outer: List[kdb.Point], holes: Iterable[List[kdb.Point]]) -> kdb.Polygon:
    """
    :return: the polygon of the rings, with their points as they are. KLayout by default leaves out a point on the line
             through its neighbors, where the edge of an abutting polygon may end: its merge can then fill a gap
             narrower than a grid unit between them (e.g. a part of an oblique hole that a division left)
    """
    polygon = kdb.Polygon(outer, True)
    for hole in holes:
        polygon.insert_hole(hole, True)
    return polygon


def _top_circuit(snapshot: ConnectivitySnapshot) -> Circuit:
    return next(circuit for circuit in snapshot.circuits if circuit.id == snapshot.top_circuit_id)


class ExtractionGeometryRegions:
    """
    The shapes of an extraction geometry as KLayout regions, as the capacitance extraction of the 2.5D engine takes
    them, like those of KLayoutExtractionContext: with the property 'net', and by the GDS pairs of the tech info
    """

    def __init__(self,
                 geometry: ExtractionGeometry,
                 snapshot: ConnectivitySnapshot,
                 tech: TechInfo):
        """
        :param geometry: valid, of the snapshot (see validate_extraction_geometry)
        """
        self.geometry = geometry
        self.snapshot = snapshot
        self.tech = tech

    @property
    def dbu(self) -> float:
        return self.geometry.database_unit_um

    @property
    def blackbox_devices(self) -> bool:
        return self.geometry.device_modeling == ExtractionGeometry.BLACK_BOX

    @cached_property
    def layout_bounds(self) -> kdb.Box:
        bounds = self.geometry.layout_bounds
        return kdb.Box(klayout_point(bounds.lower_left, 'The layout bounds'),
                       klayout_point(bounds.upper_right, 'The layout bounds'))

    @cached_property
    def regions_by_lvs_layer_name(self) -> Dict[LVSLayerName, kdb.Region]:
        """
        The net shapes of each layer that has net shapes, in the order of the geometry
        """
        net_names = {net.id: net.name for net in _top_circuit(self.snapshot).nets}
        regions: Dict[LVSLayerName, kdb.Region] = {}
        for layer in self.geometry.layers:
            if not layer.net_shapes:
                continue
            region = kdb.Region()
            region.enable_properties()
            for net_shapes in layer.net_shapes:
                net_name = net_names[net_shapes.net_id]
                what = f"net '{net_name}' on LVS layer '{layer.lvs_layer_name}'"
                for polygon in net_shapes.polygons:
                    region.insert(kdb.PolygonWithProperties(klayout_polygon(polygon, what), {'net': net_name}))
            regions[layer.lvs_layer_name] = region
        return regions

    @cached_property
    def lvs_layer_names_by_gds_pair(self) -> Dict[GDSPair, List[LVSLayerName]]:
        names_by_gds_pair, _ = extracted_lvs_layer_names(self.regions_by_lvs_layer_name.keys(), self.tech,
                                                         self.blackbox_devices)
        return names_by_gds_pair

    def shapes_of_layer(self,
                        gds_pair: GDSPair,
                        mark_device_capacitor_plates: bool = False,
                        lvs_layer_names: Optional[Sequence[LVSLayerName]] = None) -> Optional[kdb.Region]:
        """
        See KLayoutExtractionContext.shapes_of_layer
        """
        names = [name for name in self.lvs_layer_names_by_gds_pair.get(gds_pair, [])
                 if lvs_layer_names is None or name in lvs_layer_names]
        if not names:
            return None
        return layer_region([(name, self.regions_by_lvs_layer_name[name]) for name in names], self.tech,
                            mark_device_capacitor_plates)

    @cached_property
    def mos_channels(self) -> kdb.Region:
        """
        See KLayoutExtractionContext.mos_channels: the regions of the gates of the MOSFETs on the gate poly
        """
        gate_poly_gds_pair = self.tech.gds_pair(self.tech.gate_poly_layer.name)
        gate_poly_layer_ids = {layer.id for layer in self.geometry.layers
                               if self.tech.gds_pair_for_computed_layer_name.get(layer.lvs_layer_name) ==
                               gate_poly_gds_pair}
        type_by_class_id = {device_class.id: device_class.type for device_class in self.snapshot.device_classes}
        mosfet_ids = {device.id for device in _top_circuit(self.snapshot).devices
                      if type_by_class_id[device.device_class_id] in (DeviceClass.MOSFET_3, DeviceClass.MOSFET_4)}
        channels = kdb.Region()
        for region in self.geometry.terminal_regions:
            if region.device_id in mosfet_ids and region.terminal_index == MOSFET_GATE_TERMINAL_INDEX and \
                    region.layer_id in gate_poly_layer_ids:
                what = f"the gate of device {region.device_id}"
                for polygon in region.polygons:
                    channels.insert(klayout_polygon(polygon, what))
        return channels.merged()
