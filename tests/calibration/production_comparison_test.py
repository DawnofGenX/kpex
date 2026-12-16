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

"""Production extraction geometry checks for calibration conductor families."""

import klayout.db as kdb
import pytest

from kpex.calibration import production_comparison
from kpex.klayout.lvsdb_extractor import KLayoutExtractionContext, LVSDBError
from kpex.klayout.native_coordinates import NATIVE_COORDINATE_MAX
from kpex.tech_info import TechInfo
from kpex.calibration.validation import CalibrationError
from kpex_protobuf.kpex.calibration.patterns_pb2 import DIRECTIONAL_FRINGE, PARALLEL_WIRES
from kpex_protobuf.kpex.calibration.qualification_pb2 import CalibrationQualificationCaseResult


def test_isolated_plates_keep_distinct_nets_on_one_drawing(targeted_technology: TechInfo):
    boxes = [kdb.Box(0, 0, 100, 500), kdb.Box(150, 0, 250, 500), kdb.Box(300, 0, 400, 500)]
    context = KLayoutExtractionContext.from_isolated_plates(
        targeted_technology, 0.001,
        {name: ('M2', kdb.Polygon(box), box.center()) for name, box in zip(('A', 'B', 'C'), boxes)})

    circuit = context.lvsdb.netlist().circuit_by_name('plates')
    assert {net.name for net in circuit.each_net()} == {'A', 'B', 'C'}


def test_isolated_plates_reject_same_layer_short(targeted_technology: TechInfo):
    first = kdb.Box(0, 0, 200, 500)
    second = kdb.Box(150, 0, 350, 500)

    with pytest.raises(LVSDBError, match='electrically distinct'):
        KLayoutExtractionContext.from_isolated_plates(
            targeted_technology, 0.001,
            {'A': ('M2', kdb.Polygon(first), first.center()),
             'B': ('M2', kdb.Polygon(second), second.center())})


def test_signed_offset_can_place_receiver_to_left_of_origin():
    case = CalibrationQualificationCaseResult(case_id='translated')
    case.pattern.family = DIRECTIONAL_FRINGE
    dimensions = case.pattern.dimensions_grid
    dimensions.width, dimensions.length = 100, 200
    dimensions.receiver_width, dimensions.lateral_offset = 50, -200
    boxes = production_comparison._plate_boxes(case, halo_grid=80)
    assert boxes == {'A': kdb.Box(0, 0, 100, 200), 'B': kdb.Box(-100, 0, -50, 200)}


@pytest.mark.parametrize('delta', [-1, 0, 1])
def test_wire_right_edge_and_search_halo_must_fit_the_native_grid(delta: int):
    # Both individual dimensions fit. Their sum and the first search
    # point outside the halo can overflow when constructing the second wire.
    case = CalibrationQualificationCaseResult(case_id='wide-pair')
    case.pattern.family = PARALLEL_WIRES
    dimensions = case.pattern.dimensions_grid
    dimensions.width, dimensions.length = 100, 200
    right_edge = NATIVE_COORDINATE_MAX - 81 + delta
    dimensions.gap = right_edge - 2 * dimensions.width
    # The upper endpoint itself is excluded by KLayout's native range.
    if delta >= 0:
        with pytest.raises(CalibrationError, match='coordinate range'):
            production_comparison._plate_boxes(case, halo_grid=80)
    else:
        boxes = production_comparison._plate_boxes(case, halo_grid=80)
        assert boxes['B'].right == right_edge
