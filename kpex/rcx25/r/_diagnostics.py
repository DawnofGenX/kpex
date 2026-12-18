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

"""Resistance report labels and geometry in integer database units.

The reporter consumes each marker immediately. Boxes attached to nodes are
borrowed from the result and must remain unchanged. Point markers extend
five database units on either side of the pin or node for visibility.
"""

from typing import Mapping, Tuple

from kpex_protobuf.kpex.geometry.shapes_pb2 import Box, Point
from kpex_protobuf.kpex.layout.location_pb2 import Location
from kpex_protobuf.kpex.r.r_network_pb2 import RElement, RNode


def point_marker_box(point: Point) -> Box:
    radius = 5
    return Box(lower_left=Point(x=point.x - radius, y=point.y - radius),
               upper_right=Point(x=point.x + radius, y=point.y + radius),
               net=point.net)


def _node_box(node: RNode) -> Box:
    match node.location.kind:
        case Location.LOCATION_KIND_POINT:
            return point_marker_box(node.location.point)
        case Location.LOCATION_KIND_BOX:
            return node.location.box
        case _:
            raise NotImplementedError(f"Resistance marker for location kind {node.location.kind!r}")


def node_marker(node: RNode) -> Tuple[str, Box]:
    match node.node_kind:
        case RNode.KIND_UNSPECIFIED:
            kind = '???'
        case RNode.KIND_PIN:
            kind = 'Pin'
        case RNode.KIND_DEVICE_TERMINAL:
            kind = 'Device Terminal'
        case RNode.KIND_WIRE_JUNCTION:
            kind = 'Wire Junction'
        case RNode.KIND_VIA_JUNCTION:
            kind = 'Via Junction'
        case RNode.KIND_EXCLUSION_PORT:
            kind = 'Exclusion Port'
        case _:
            raise NotImplementedError(f"Resistance marker for node kind {node.node_kind!r}")
    title = f"[{kind}] {node.node_name}, port net {node.net_name}, layer {node.layer_name}"
    return title, _node_box(node)


def element_marker(element: RElement, nodes: Mapping[int, RNode]) -> Tuple[str, Box, Box]:
    """Resolve both ends by ID within this network. The renderer joins the box centers."""
    a = nodes[element.node_a.node_id]
    b = nodes[element.node_b.node_id]
    if element.resistance >= 0.001:
        resistance = f"{round(element.resistance, 3)} Ω"
    else:
        resistance = f"{round(element.resistance * 1000.0, 6)} mΩ"
    title = f"{a.node_name} ({a.layer_name}) ↔︎ {b.node_name} ({b.layer_name}): {resistance}"
    return title, _node_box(a), _node_box(b)
