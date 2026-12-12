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

"""Verify a saved, completed rectangle fit by replaying its qualification and fit."""

from dataclasses import dataclass
from math import isclose, isfinite
from pathlib import Path
from typing import Tuple

from google.protobuf.message import Message

from ..common.artifacts import read_message, sha256_file
from .fit_evidence import read_verified_qualification
from .qualification import QualificationEvaluation
from .rectangle_report import RectangleFitFamily, RectangleReport, build_rectangle_fit
from .validation import CalibrationError, validate_number
from kpex_protobuf.kpex.calibration.overlap_fit_pb2 import CalibrationOverlapFitReport
from kpex_protobuf.kpex.calibration.qualification_pb2 import CalibrationQualificationStatus
from kpex_protobuf.kpex.calibration.substrate_fit_pb2 import CalibrationSubstrateFitReport

_FIT_ROUNDOFF_RELATIVE_TOLERANCE: float = 1e-12


@dataclass(frozen=True)
class VerifiedRectangleFit:
    report: RectangleReport
    qualification: QualificationEvaluation
    fit_sha256: str
    artifact_digests: Tuple[Tuple[Path, str], ...]

    def verify_unchanged(self):
        for path, digest in self.artifact_digests:
            if sha256_file(path) != digest:
                raise CalibrationError(f"Evidence '{path}' changed during rectangle fit replay")


def replay_rectangle_fit(fit_path: Path, study_path: Path, qualification_path: Path,
                         family: RectangleFitFamily) -> VerifiedRectangleFit:
    """Return a completed, accepted or rejected fit recomputed from qualified evidence."""
    fit_digest = sha256_file(fit_path)
    match family:
        case RectangleFitFamily.OVERLAP:
            saved = read_message(fit_path, CalibrationOverlapFitReport())
            target_field = 'overlap'
        case RectangleFitFamily.SUBSTRATE:
            saved = read_message(fit_path, CalibrationSubstrateFitReport())
            target_field = 'substrate'
        case _:
            raise NotImplementedError(f'Replay for rectangle fit family {family}')
    if saved.schema_version != 1 or not saved.kpex_version or not saved.target.HasField(target_field):
        raise CalibrationError(f'Expected a schema version 1 {target_field} fit report with a bound target')
    _require_completed_fit(saved)
    validate_number(saved.residual_budget_f, 'residual_budget_f', 0)
    if saved.qualification_sha256 != sha256_file(qualification_path) or saved.study_sha256 != sha256_file(study_path):
        raise CalibrationError('Fit does not reference the supplied qualification and study digests')

    qualification_digest, evidence = read_verified_qualification(study_path, qualification_path)
    if any(case.status != CalibrationQualificationStatus.STABILIZED for case in evidence.report.cases):
        raise CalibrationError('Rectangle fit replay requires stabilized qualification for every case')
    replayed = build_rectangle_fit(evidence, qualification_digest, saved.residual_budget_f, family)
    _require_completed_fit(replayed)
    if not _matches_replayed_fit(saved, replayed):
        raise CalibrationError(f"{target_field.capitalize()} fit report for target '{replayed.target.id}' "
                               'differs from the replayed fit')
    verified = VerifiedRectangleFit(replayed, evidence, fit_digest,
                                    ((fit_path, fit_digest), (study_path, replayed.study_sha256),
                                     (qualification_path, qualification_digest)))
    verified.verify_unchanged()
    return verified


def _require_completed_fit(report: RectangleReport):
    fit = report.fit
    if (fit.status not in (fit.ACCEPTED, fit.REJECTED) or not fit.HasField('condition_number')
            or not fit.training_samples or not fit.validation_samples):
        raise CalibrationError('Rectangle fit replay requires a completed fit with training and validation samples')


def _accept_roundoff(replayed: Message, saved: Message, fields: Tuple[str, ...], *, scale: float = 0):
    """Align arithmetic outputs within roundoff while preserving field presence."""
    tolerance = _FIT_ROUNDOFF_RELATIVE_TOLERANCE
    absolute_tolerance = scale * tolerance if isfinite(scale) else 0
    for field in fields:
        if replayed.DESCRIPTOR.fields_by_name[field].has_presence and (
                not replayed.HasField(field) or not saved.HasField(field)):
            continue
        replayed_value, saved_value = getattr(replayed, field), getattr(saved, field)
        if (isfinite(saved_value) and isfinite(replayed_value)
                and isclose(replayed_value, saved_value, rel_tol=tolerance, abs_tol=absolute_tolerance)):
            setattr(replayed, field, saved_value)


def _matches_replayed_fit(saved: RectangleReport, fit: RectangleReport) -> bool:
    # Normalize only arithmetic outputs. Case roles, signed values outside
    # roundoff, input metadata, diagnostics and the fit decision must still match.
    if isinstance(fit, CalibrationSubstrateFitReport):
        area_field = 'area_capacitance_f_per_um2'
        area_change = 'area_capacitance_change_f_per_um2'
        edge_field = 'perimeter_capacitance_f_per_um'
        responses = ('area_capacitance_response_f_per_um2', 'perimeter_capacitance_response_f_per_um',
                     'constant_offset_response_f')
    elif isinstance(fit, CalibrationOverlapFitReport):
        area_field = 'area_coupling_f_per_um2'
        area_change = 'area_coupling_change_f_per_um2'
        edge_field = 'edge_coupling_f_per_um'
        responses = ()
    else:
        raise NotImplementedError(f'Fit replay comparison for {type(fit).__name__}')
    replayed = type(fit)()
    replayed.CopyFrom(fit)
    replayed.kpex_version = saved.kpex_version
    result = replayed.fit
    cap_scale_f = max(sample.solver_coupling_ab_f for sample in result.training_samples)
    edge_scale = max(sample.solver_coupling_ab_f / (2 * (sample.width_um + sample.length_um))
                     for sample in result.training_samples)
    _accept_roundoff(result, saved.fit, (area_field, 'condition_number', *responses))
    _accept_roundoff(result, saved.fit, (edge_field,), scale=edge_scale)
    _accept_roundoff(result, saved.fit, ('constant_offset_f',), scale=cap_scale_f)
    for ours, theirs in ((result.training_samples, saved.fit.training_samples),
                         (result.validation_samples, saved.fit.validation_samples)):
        for observed, supplied in zip(ours, theirs):
            _accept_roundoff(observed, supplied, ('predicted_coupling_f', 'residual_f'),
                             scale=observed.solver_coupling_ab_f)
    for observed, supplied in zip(replayed.refinement_sensitivity, saved.refinement_sensitivity):
        for level, saved_level in zip(observed.levels, supplied.levels):
            _accept_roundoff(level, saved_level, (area_field, *responses))
            _accept_roundoff(level, saved_level, (area_change,), scale=abs(getattr(fit.fit, area_field)))
            if isinstance(fit, CalibrationSubstrateFitReport):
                _accept_roundoff(level, saved_level, (edge_field, 'perimeter_capacitance_change_f_per_um'),
                                 scale=edge_scale)
            _accept_roundoff(level, saved_level, ('max_abs_training_residual_f',), scale=cap_scale_f)
            for sample, saved_sample in zip(level.validation_samples, saved_level.validation_samples):
                _accept_roundoff(sample, saved_sample, ('predicted_coupling_f', 'residual_f', 'residual_change_f'),
                                 scale=sample.solver_coupling_ab_f)
    return replayed == saved
