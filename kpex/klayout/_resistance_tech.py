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

"""Translate resistance materials and KLayout solver settings to the existing request."""

from dataclasses import dataclass
from typing import Callable

from kpex.rcx25.r._materials import Conductor, ResistanceMaterials, Via
from kpex_protobuf.kpex.klayout.r_extractor_tech_pb2 import RExtractorTech


@dataclass(frozen=True)
class KLayoutResistanceOptions:
    substrate_algorithm: RExtractorTech.Algorithm
    wire_algorithm: RExtractorTech.Algorithm
    delaunay_b: float
    delaunay_amax: float  # µm²
    via_merge_distance: float  # µm
    skip_simplify: bool

    def populate(self, tech: RExtractorTech, materials: ResistanceMaterials, layer_id: Callable[[int, int], int]):
        # Looking up a layer can allocate its ID. Visit the cut before either of its conductors.
        tech.skip_simplify = self.skip_simplify
        for layer in materials.layers:
            identifier = layer_id(*layer.gds_pair)
            match layer:
                case Conductor():
                    entry = tech.conductors.add()
                    entry.resistance = layer.sheet_resistance_ohms
                    entry.algorithm = self.wire_algorithm if layer.is_wire else self.substrate_algorithm
                    entry.triangulation_min_b = self.delaunay_b
                    entry.triangulation_max_area = self.delaunay_amax
                case Via():
                    entry = tech.vias.add()
                    entry.bottom_conductor.id = layer_id(*layer.bottom)
                    entry.top_conductor.id = layer_id(*layer.top)
                    entry.resistance = layer.resistance_ohm_um2
                    entry.merge_distance = self.via_merge_distance
                case _:
                    raise NotImplementedError(f"Preparing KLayout resistance technology for {layer!r}")
            entry.layer.id = identifier
            entry.layer.canonical_layer_name = layer.canonical_layer_name
            entry.layer.lvs_layer_name = layer.lvs_layer_name
