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

"""Compare both review scenarios with the same held-out rectangle measurements."""

from itertools import permutations
import math
from pathlib import Path
from typing import Dict, List, Tuple

import klayout.db as kdb

from ..klayout.lvsdb_extractor import KLayoutExtractionContext, LVSDBError
from ..klayout.native_coordinates import is_supported_native_coordinate
from ..rcx25.extraction_results import NetCoupleKey
from ..rcx25.extractor import CExtractionTechError, RCX25Extractor
from ..rcx25.pex_mode import PEXMode
from ..tech_info import TechInfo
from .fit_evidence import micrometers
from .qualification import QualificationEvaluation, charge_rows
from .validation import CalibrationError
from kpex_protobuf.kpex.calibration.coefficients_pb2 import (
    CalibrationTarget, HALO_NORMALIZED, LayerProfileBinding,
)
from kpex_protobuf.kpex.calibration.patterns_pb2 import VALIDATION
from kpex_protobuf.kpex.calibration.production_comparison_pb2 import CalibrationRectangleComparison
from kpex_protobuf.kpex.calibration.qualification_pb2 import CalibrationQualificationCaseResult
from kpex_protobuf.kpex.tech.tech_pb2 import ComputedLayerInfo


def _plate_layer(technology: TechInfo, binding: LayerProfileBinding) -> str:
    names = technology.lvs_layer_names_by_process_layer_name.get(binding.process_profile, [])
    regular = [name for name in names
               if technology.computed_layer_info_by_name[name].kind == ComputedLayerInfo.KIND_REGULAR
               and technology.computed_layer_info_by_name[name].original_layer_name == binding.canonical_layer]
    if len(regular) != 1:
        raise CalibrationError(f"Expected one regular LVS layer for '{binding.canonical_layer}' "
                               f"on '{binding.process_profile}', found {regular}")
    layer = regular[0]
    pair = technology.gds_pair_for_computed_layer_name[layer]
    if technology.canonical_layer_name_by_gds_pair.get(pair) != binding.canonical_layer:
        raise CalibrationError(f"Computed layer '{layer}' maps to a different capacitance table layer")
    return layer


def _predict(technology: TechInfo, bindings: Dict[str, LayerProfileBinding],
             case: CalibrationQualificationCaseResult, scale: bool, report_path: Path
             ) -> Dict[Tuple[str, str], float]:
    dimensions = case.pattern.dimensions_grid
    dbu = float(micrometers(1, case.units))
    halo = technology.tech.process_parasitics.side_halo / dbu
    # The edge search includes the first grid point outside the halo.
    if not math.isfinite(halo) or halo < 0 or not is_supported_native_coordinate(
            max(dimensions.width, dimensions.length) + int(halo) + 1):
        raise CalibrationError(f"Case '{case.case_id}' with its side halo exceeds the KLayout coordinate range")
    box = kdb.Box(0, 0, dimensions.width, dimensions.length)
    plates = {name: (_plate_layer(technology, binding), kdb.Polygon(box), box.center())
              for name, binding in bindings.items()}
    try:
        context = KLayoutExtractionContext.from_isolated_plates(technology, dbu, plates)
        extractor = RCX25Extractor(pex_context=context, pex_mode=PEXMode.CC, scale_ratio_to_fit_halo=scale,
                                   delaunay_amax=0.0, delaunay_b=0.5, tech_info=technology,
                                   report_path=str(report_path), report_caps=False)
        capacitances_ff = extractor.extract().summarize().capacitances
    except (LVSDBError, CExtractionTechError, RuntimeError) as exc:
        raise CalibrationError(f"Case '{case.case_id}' failed KPEX/2.5D extraction: {exc}") from exc

    nets = {name: name for name in bindings}
    nets[case.pattern.measurement.reference.profile] = context.substrate_net_name
    branches = {(a, b): NetCoupleKey(nets[a], nets[b]).normed() for a, b in permutations(nets, 2)}
    if set(capacitances_ff).difference(branches.values()):
        raise CalibrationError(f"Case '{case.case_id}' produced unexpected KPEX/2.5D conductors")
    result = {}
    for pair, key in branches.items():
        # A completely shielded pair or a zero table entry can have no branch.
        value = capacitances_ff.get(key, 0.0) * 1e-15
        if not math.isfinite(value):
            raise CalibrationError(f"Case '{case.case_id}' has nonfinite {pair} coupling")
        result[pair] = value
    return result


def compare_rectangles(evidence: QualificationEvaluation, target: CalibrationTarget,
                       base: TechInfo, candidate: TechInfo, scratch: Path) -> List[CalibrationRectangleComparison]:
    """Run the production CC extractor on validation cases from a verified rectangle fit."""
    if target.HasField('overlap'):
        bindings = {'A': target.overlap.bottom, 'B': target.overlap.top}
    elif target.HasField('substrate'):
        bindings = {'A': target.substrate.layer}
    else:
        raise CalibrationError(f"Target '{target.id}' requires an overlap or substrate binding")

    comparisons = []
    for case in evidence.report.cases:
        if case.pattern.role != VALIDATION:
            continue
        reference = evidence.references[case.case_id]
        preparation = reference.run.preparation
        scale = preparation.fringe_scale_mode == HALO_NORMALIZED
        comparison = CalibrationRectangleComparison(
            case_id=case.case_id,
            width_um=float(micrometers(case.pattern.dimensions_grid.width, case.units)),
            length_um=float(micrometers(case.pattern.dimensions_grid.length, case.units)),
            technology_side_halo_um=preparation.technology_side_halo_um,
            fringe_scale_mode=preparation.fringe_scale_mode,
        )
        baseline = _predict(base, bindings, case, scale, scratch / 'base.rdb')
        proposed = _predict(candidate, bindings, case, scale, scratch / 'candidate.rdb')
        native = reference.evaluation.native_matrix
        values = charge_rows(native)
        positions = {name: index for index, name in enumerate(native.conductor_ids)}
        if set(positions) != {*bindings, case.pattern.measurement.reference.profile}:
            raise CalibrationError(f"Case '{case.case_id}' lacks a matching native conductor matrix")
        for (charge, excitation), base_f in baseline.items():
            solver_f = -float(values[positions[charge], positions[excitation]])
            candidate_f = proposed[charge, excitation]
            item = comparison.couplings.add(
                solver_coupling_f=solver_f, base_coupling_f=base_f, candidate_coupling_f=candidate_f,
                base_residual_f=base_f - solver_f, candidate_residual_f=candidate_f - solver_f,
                below_resolution=abs(solver_f) <= evidence.report.study.tolerance.absolute_floor_f,
            )
            item.entry.charge_conductor_id = charge
            item.entry.excitation_conductor_id = excitation
            item.entry.derivation = case.primary_derivation
            changes = [delta for refinement in case.refinements for step in refinement.changes[-2:]
                       for delta in step.entries if delta.entry == item.entry]
            if changes:
                item.maximum_refinement_change_f = max(abs(delta.signed_delta_f) for delta in changes)
                item.numerical_allowance_f = changes[0].allowed_change_f
        comparisons.append(comparison)
    return comparisons
