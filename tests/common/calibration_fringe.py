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

"""Independent rectangular fringe references and a shared test-pattern specification."""

import math
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from google.protobuf.json_format import MessageToDict
import pytest

from kpex.pdk_config import PDK
from kpex.tech_info import TechInfo
from kpex_protobuf.kpex.calibration.qualification_pb2 import CalibrationQualificationStudy
from tests.common.calibration_study import make_study, mock_solver, qualify_two_wire_study

from kpex_protobuf.kpex.calibration.patterns_pb2 import PatternSetSpecification, TRAINING, VALIDATION


def reference_weights(width: float, receiver_width: float, offset: float,
                      *, halo: float = 8.0, overlap_af: float = 3.0, scaled: bool = True) -> Tuple[float, float, float]:
    # Closed form of the documented atan model, independent of production geometry/integration code.
    left, right = width + offset, width + offset + receiver_width
    alpha = overlap_af / 50
    denominator = math.atan(alpha * halo) if scaled else math.pi / 2

    def edge(first: float, last: float) -> float:
        first, last = max(0.0, first), min(halo, last)
        return (math.atan(alpha * last) - math.atan(alpha * first)) / denominator if last > first else 0.0

    return (edge(-right, -left) + edge(left - width, right - width),
            edge(left - width, left) + edge(-right, width - right),
            max(0.0, min(width, right) - max(0.0, left)))


def reference_coupling(width: float, receiver_width: float, offset: float, length: float,
                        *, scaled: bool = True, halo: float = 8.0, overlap_af: float = 3.0) -> float:
    edge_to_receiver, receiver_to_edge, overlap = reference_weights(width, receiver_width, offset, scaled=scaled, halo=halo, overlap_af=overlap_af)
    return (40e-18 * edge_to_receiver + 70e-18 * receiver_to_edge + overlap_af * 1e-18 * overlap) * length + (width + receiver_width) * 1e-18


CrossSection = Tuple[float, float, float]


def fringe_patterns(*, symmetric: bool = False, scaled: bool = True, grid_um: str = '0.001',
                    cross_sections: Optional[Sequence[CrossSection]] = None,
                    lower: Tuple[str, str] = ('routing1', 'M1'),
                    upper: Tuple[str, str] = ('routing2', 'M2')) -> PatternSetSpecification:
    specification = PatternSetSpecification(schema_version=1, grid_um=grid_um,
        fringe_scale_mode='HALO_NORMALIZED' if scaled else 'UNSCALED')
    for name, first, second in (('up', lower, upper), ('down', upper, lower)):
        target = specification.targets.add(id=name).sideoverlap
        target.edge.canonical_layer, target.edge.process_profile = first
        target.receiver.canonical_layer, target.receiver.process_profile = second
    overlap = specification.fixed_inputs.add(id='overlap').overlap
    overlap.top.canonical_layer, overlap.top.process_profile = upper
    overlap.bottom.canonical_layer, overlap.bottom.process_profile = lower
    if symmetric:
        cross_sections = [(1, 1, offset) for offset in (0.2, 0.5, -0.5, 0.8)]
    elif cross_sections is None:
        cross_sections = [(1, 2, 0.2), (3, 1, 0.5), (2, 1, -0.5), (1.5, 2.5, 0.8)]
    for index, (width, receiver_width, offset) in enumerate(cross_sections):
        for length in (2, 4, 6, 8):
            pattern = specification.patterns.add(id=f'section{index}_length{length}', width_um=str(width),
                length_um=str(length), role=VALIDATION if length == 6 else TRAINING,
                target_ids=['up', 'down'], fixed_input_ids=['overlap'])
            pattern.directional_fringe.edge_layer, pattern.directional_fringe.receiver_layer = lower[1], upper[1]
            pattern.directional_fringe.receiver_width_um = str(receiver_width)
            pattern.directional_fringe.lateral_offset_um = str(offset)
    return specification


def fringe_study(root: Path, tech: TechInfo, monkeypatch: pytest.MonkeyPatch, *, symmetric: bool = False,
          variant_error: Optional[str] = None, negative_joint_prediction: bool = False,
          ba_slope_offset_f_per_um: float = 0, held_out_length_error_f: float = 0.0,
          lower: Tuple[str, str] = ('routing1', 'M1'), upper: Tuple[str, str] = ('routing2', 'M2'),
          grid_um: str = '0.001', substrate: str = 'substrate', overlap_af: float = 3.0,
          cross_sections: Optional[Sequence[CrossSection]] = None
          ) -> Tuple[CalibrationQualificationStudy, Path]:
    specification = fringe_patterns(symmetric=symmetric, grid_um=grid_um, lower=lower, upper=upper,
                                    cross_sections=cross_sections)
    if negative_joint_prediction:
        for pattern in specification.patterns:
            if pattern.directional_fringe.lateral_offset_um == '0.8' and pattern.role == VALIDATION:
                pattern.length_um = '0.1'
    geometries = {item.id: (float(item.width_um), float(item.directional_fringe.receiver_width_um),
                           float(item.directional_fringe.lateral_offset_um), float(item.length_um))
                  for item in specification.patterns}

    def matrix(case_id: str, variant: str) -> List[List[float]]:
        width, receiver, offset, length = geometries[case_id]
        coupling = reference_coupling(width, receiver, offset, length,
                                      halo=tech.tech.process_parasitics.side_halo, overlap_af=overlap_af)
        if offset == 0.2 and length == 6:
            coupling += held_out_length_error_f
        if negative_joint_prediction and offset == 0.8:
            slope = (coupling - (width + receiver) * 1e-18) / length
            coupling = 3 * slope * length - 0.2 * slope
        if variant == variant_error and offset == 0.8:
            coupling += 1e-19 * length
        coupling /= 1e-6
        ba_offset = (1e-20 + ba_slope_offset_f_per_um * length) / 1e-6
        return [[9e-9, -2e-9, -coupling], [-2e-9, 8e-9, -2e-9], [-coupling - ba_offset, -2e-9, 9e-9]]

    mock_solver(monkeypatch, matrix, conductor_labels=('g1_B', f'g2_{substrate}', 'g3_A'))
    return make_study(root, tech, MessageToDict(specification, preserving_proto_field_name=True),
                      fake=True, case_count=len(specification.patterns))



def nominal_fringe_evidence(root: Path, *, held_out_length_error_f: float = 0.0,
                           overlap_af: float = 147.57,
                           cross_sections: Optional[Sequence[CrossSection]] = None) -> Tuple[Path, Path]:
    """Prepare and qualify both ordered nominal met1/met2 terms with synthetic matrices."""
    tech = TechInfo.from_catalog(PDK.SKY130A.config.tech_catalog_path, None, scenario_id='nominal')
    with pytest.MonkeyPatch.context() as monkeypatch:
        study, path = fringe_study(root, tech, monkeypatch, lower=('met1', 'met1'), upper=('met2', 'met2'),
                                   grid_um='0.0001', substrate='subs', overlap_af=overlap_af,
                                   held_out_length_error_f=held_out_length_error_f, cross_sections=cross_sections)
    return qualify_two_wire_study(root, study, path, 'subs')
