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

"""Verify a saved, completed fit by replaying its qualification and fit."""

from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, replace
from math import isclose, isfinite, ulp
from pathlib import Path
from sys import float_info
from typing import Callable, Mapping, Optional, Sequence, Set, Tuple, Union

from google.protobuf.message import Message

from ..common.artifacts import artifact_path, read_message, sha256_file, verify_artifacts
from .fit_evidence import read_verified_qualification, validation_coordinates
from .fringe_fit import MAX_FRINGE_CONDITION_NUMBER, FringeFit, evaluate_fringe_fit, fit_fringe_sections
from .fringe_report import build_fringe_fit
from .sidewall_report import build_sidewall_fit, validation_gaps
from .overlap_dependency import checked_overlap_input
from .qualification import QualificationEvaluation
from .rectangle_report import RectangleFitFamily, RectangleReport, build_rectangle_fit
from .validation import CalibrationError, validate_number
from kpex_protobuf.kpex.calibration.solving_pb2 import CalibrationCollection
from kpex_protobuf.kpex.calibration.fit_pb2 import CalibrationFitInput
from kpex_protobuf.kpex.calibration.fringe_fit_pb2 import (
    CalibrationFringeFitReport, CalibrationFringeFitResult, CalibrationFringeSensitivityLevel,
)
from kpex_protobuf.kpex.calibration.patterns_pb2 import TRAINING
from kpex_protobuf.kpex.calibration.sidewall_fit_pb2 import CalibrationSidewallFitReport
from kpex_protobuf.kpex.calibration.overlap_fit_pb2 import CalibrationOverlapFitReport
from kpex_protobuf.kpex.calibration.qualification_pb2 import CalibrationQualificationStatus
from kpex_protobuf.kpex.calibration.substrate_fit_pb2 import CalibrationSubstrateFitReport

_FIT_ROUNDOFF_RELATIVE_TOLERANCE: float = 1e-12


FitReport = Union[RectangleReport, CalibrationSidewallFitReport, CalibrationFringeFitReport]


@dataclass(frozen=True)
class VerifiedFit:
    report: FitReport
    qualification: QualificationEvaluation
    fit_sha256: str
    study_path: Path
    artifact_digests: Tuple[Tuple[Path, str], ...]

    def verify_unchanged(self):
        for path, digest in self.artifact_digests:
            if sha256_file(path) != digest:
                raise CalibrationError(f"Evidence '{path}' changed during fit replay")


def verify_fit_sources(fits: Sequence[VerifiedFit], *,
                       input_context: Optional[Callable[[int], AbstractContextManager[None]]] = None):
    def context(index: int) -> AbstractContextManager[None]:
        return input_context(index) if input_context is not None else nullcontext()

    # Recheck the transitive artifacts as well as the three root digests
    # before publication. Shared collections only need their bytes read once.
    checked: Set[Tuple[Path, str]] = set()
    for index, fit in enumerate(fits):
        with context(index):
            study = fit.qualification.report.study
            for item in study.collections:
                collection = item.collection
                path = artifact_path(fit.study_path.parent, collection.path)
                key = path, collection.sha256
                if key in checked:
                    continue
                if sha256_file(path) != collection.sha256:
                    raise CalibrationError(f"Collection '{path}' changed during fit replay")
                saved = read_message(path, CalibrationCollection())
                verify_artifacts(path.parent, saved.artifacts)
                if sha256_file(path) != collection.sha256:
                    raise CalibrationError(f"Collection '{path}' changed during fit replay")
                checked.add(key)
    for index, fit in enumerate(fits):
        with context(index):
            fit.verify_unchanged()


def fit_input_paths(directory: Path, entry: CalibrationFitInput
                    ) -> Tuple[FitReport, Path, Path, Path]:
    # The arm selects the report type. External paths are resolved relative
    # to the specification, which may sit outside a solver study directory.
    match entry.WhichOneof('fit'):
        case 'overlap_fit_path':
            prototype, fit = CalibrationOverlapFitReport(), entry.overlap_fit_path
        case 'substrate_fit_path':
            prototype, fit = CalibrationSubstrateFitReport(), entry.substrate_fit_path
        case 'sidewall_fit_path':
            prototype, fit = CalibrationSidewallFitReport(), entry.sidewall_fit_path
        case 'fringe_fit_path':
            prototype, fit = CalibrationFringeFitReport(), entry.fringe_fit_path
        case _:
            raise CalibrationError('Each fit input requires one overlap, substrate, sidewall or fringe report')
    paths = (fit, entry.study_path, entry.qualification_path)
    if any(not value.strip() or '\x00' in value for value in paths):
        raise CalibrationError('Each fit input requires fit, study and qualification paths without NULs')
    return prototype, directory / fit, directory / entry.study_path, directory / entry.qualification_path


def replay_overlap_input(path: Path) -> VerifiedFit:
    """Check all three artifacts of an explicit overlap input before fitting fringe."""
    specification = read_message(path, CalibrationFitInput())
    prototype, fit, study, qualification = fit_input_paths(path.absolute().parent, specification)
    if not isinstance(prototype, CalibrationOverlapFitReport):
        raise CalibrationError('Fringe fitting requires an overlap fit input')
    return replay_fit(fit, study, qualification, prototype)


def replay_fit(fit_path: Path, study_path: Path, qualification_path: Path, prototype: FitReport, *,
               overlaps: Optional[Mapping[str, VerifiedFit]] = None) -> VerifiedFit:
    """Verify a completed fit against qualified evidence before using its coefficients."""
    fit_digest = sha256_file(fit_path)
    saved = read_message(fit_path, prototype)
    if saved.schema_version != 1 or not saved.kpex_version:
        raise CalibrationError('Expected a schema version 1 fit report with a source version')
    _require_completed_fit(saved)
    validate_number(saved.residual_budget_f, 'residual_budget_f', 0)
    if saved.qualification_sha256 != sha256_file(qualification_path) or saved.study_sha256 != sha256_file(study_path):
        raise CalibrationError('Fit does not reference the supplied qualification and study digests')

    qualification_digest, evidence = read_verified_qualification(study_path, qualification_path)
    if any(case.status != CalibrationQualificationStatus.STABILIZED for case in evidence.report.cases):
        raise CalibrationError('Candidate replay requires stabilized qualification for every case')
    budget = saved.residual_budget_f
    if isinstance(saved, CalibrationOverlapFitReport):
        replayed = build_rectangle_fit(evidence, qualification_digest, budget, RectangleFitFamily.OVERLAP)
        label = f"Overlap fit report for target '{replayed.target.id}'"
    elif isinstance(saved, CalibrationSubstrateFitReport):
        replayed = build_rectangle_fit(evidence, qualification_digest, budget, RectangleFitFamily.SUBSTRATE)
        label = f"Substrate fit report for target '{replayed.target.id}'"
    elif isinstance(saved, CalibrationSidewallFitReport):
        gaps = validation_gaps(saved.validation_gaps_um)
        replayed = build_sidewall_fit(evidence, qualification_digest, budget, gaps)
        label = f"Sidewall fit report for target '{replayed.target.id}'"
    elif isinstance(saved, CalibrationFringeFitReport):
        offsets = validation_coordinates(saved.validation_offsets_um, 'Validation offsets')
        overlap_input = None
        if saved.HasField('overlap_dependency'):
            dependency = saved.overlap_dependency
            if not overlaps or dependency.fit_sha256 not in overlaps:
                raise CalibrationError(f"Fringe targets '{saved.edge_to_receiver_target.id}' and "
                                       f"'{saved.receiver_to_edge_target.id}' require the exact overlap fit "
                                       f"'{dependency.fit_sha256}' in the candidate specification")
            overlap_input = checked_overlap_input(overlaps[dependency.fit_sha256])
            if overlap_input.to_proto() != dependency:
                raise CalibrationError(f"Fringe input '{saved.fixed_overlap_input.id}' has inconsistent evidence digests")
        check = _fringe_replay(saved) if saved.fit.status == saved.fit.ACCEPTED else None
        replayed = build_fringe_fit(evidence, qualification_digest, budget, offsets,
                                    overlap_input=overlap_input, verify_fit=check)
        label = (f"Fringe fit report for targets '{replayed.edge_to_receiver_target.id}' "
                 f"and '{replayed.receiver_to_edge_target.id}'")
    else:
        raise NotImplementedError(f'Fit replay for {type(saved).__name__}')
    _require_completed_fit(replayed)
    if not _matches_replayed_fit(saved, replayed):
        raise CalibrationError(f'{label} differs from the replayed fit')
    # Replay verifies the whole report. Use the same recorded values for
    # downstream fits and table rows even when local arithmetic rounds differently.
    verified = VerifiedFit(saved, evidence, fit_digest, study_path,
                           ((fit_path, fit_digest), (study_path, saved.study_sha256),
                            (qualification_path, qualification_digest)))
    verified.verify_unchanged()
    return verified


def _require_completed_fit(report: FitReport):
    fit = report.fit
    if (fit.status not in (fit.ACCEPTED, fit.REJECTED) or not fit.HasField('condition_number')
            or not fit.training_samples or not fit.validation_samples):
        raise CalibrationError('Candidate replay requires a completed fit with training and validation samples')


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


def _align_rectangle_parameters(saved: RectangleReport, fit: RectangleReport, cap_scale_f: float):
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
    result = fit.fit
    edge_scale = max(sample.solver_coupling_ab_f / (2 * (sample.width_um + sample.length_um))
                     for sample in result.training_samples)
    _accept_roundoff(result, saved.fit, (area_field, 'condition_number', *responses))
    _accept_roundoff(result, saved.fit, (edge_field,), scale=edge_scale)
    _accept_roundoff(result, saved.fit, ('constant_offset_f',), scale=cap_scale_f)
    for observed, supplied in zip(fit.refinement_sensitivity, saved.refinement_sensitivity):
        for level, saved_level in zip(observed.levels, supplied.levels):
            _accept_roundoff(level, saved_level, (area_field, *responses))
            _accept_roundoff(level, saved_level, (area_change,), scale=abs(getattr(fit.fit, area_field)))
            if isinstance(fit, CalibrationSubstrateFitReport):
                _accept_roundoff(level, saved_level, (edge_field, 'perimeter_capacitance_change_f_per_um'),
                                 scale=edge_scale)


def _fringe_replay(saved: CalibrationFringeFitReport) -> Callable[[FringeFit], FringeFit]:
    """Check each recorded pair against its own length fits before allowing roundoff."""
    budget = saved.residual_budget_f
    sections = saved.fit.cross_sections
    # The report builder visits the reference first, then each refinement
    # in report order. The final message comparison also checks that order.
    recorded = iter([saved.fit, *(level for axis in saved.refinement_sensitivity for level in axis.levels)])

    def mismatch() -> CalibrationError:
        return CalibrationError(f"Fringe fit report for targets '{saved.edge_to_receiver_target.id}' "
                                f"and '{saved.receiver_to_edge_target.id}' differs from the replayed fit")

    for section in sections:
        slope_error = section.predicted_distributed_coupling_f_per_um - section.distributed_coupling_f_per_um
        if not (abs(section.distributed_coupling_error_f) <= budget
                and abs(slope_error) * section.evaluation_length_um <= budget):
            raise mismatch()

    def check(fit: FringeFit) -> FringeFit:
        supplied = next(recorded, None)
        if supplied is None or len(sections) != len(fit.sections):
            raise mismatch()
        samples = list(supplied.validation_samples)
        if isinstance(supplied, CalibrationFringeFitResult):
            samples.extend(supplied.training_samples)
        elif not 0 <= supplied.max_abs_training_residual_f <= budget:
            raise mismatch()
        if not all(abs(sample.residual_f) <= budget and sample.predicted_coupling_f >= 0
                   and abs(sample.predicted_coupling_f - sample.solver_coupling_ab_f) <= budget for sample in samples):
            raise mismatch()

        # Verify the integral before using any recorded weights.
        largest_shift_ulps = 0.0
        for ours, theirs in zip(fit.sections, sections):
            for value, weight in ((ours.edge_to_receiver_weight, theirs.edge_to_receiver_weight),
                                  (ours.receiver_to_edge_weight, theirs.receiver_to_edge_weight)):
                if not isclose(value, weight, rel_tol=_FIT_ROUNDOFF_RELATIVE_TOLERANCE):
                    raise mismatch()
                if ours.role == TRAINING:
                    largest_shift_ulps = max(largest_shift_ulps, abs(value - weight) / ulp(value))

        weighted = tuple(replace(section, edge_to_receiver_weight=other.edge_to_receiver_weight,
                                 receiver_to_edge_weight=other.receiver_to_edge_weight)
                         for section, other in zip(fit.sections, sections))
        candidate = replace(fit, sections=weighted,
                            edge_to_receiver_coefficient_f_per_um=supplied.edge_to_receiver_coefficient_f_per_um,
                            receiver_to_edge_coefficient_f_per_um=supplied.receiver_to_edge_coefficient_f_per_um)
        if evaluate_fringe_fit(candidate, budget).diagnostics:
            raise mismatch()

        if isinstance(supplied, CalibrationFringeFitResult):
            # Only the reference records length slopes and intercepts.
            # Check their joint effect against the verified measurements,
            # even if the report retained the original predictions.
            complete = tuple(replace(section, end_correction_f=other.end_correction_f,
                                     distributed_coupling_f_per_um=other.distributed_coupling_f_per_um)
                             for section, other in zip(weighted, sections))
            for section in complete:
                slope = section.distributed_coupling_f_per_um
                if slope < 0:
                    raise mismatch()
                for item in section.observations:
                    predicted = slope * item.length_um + section.end_correction_f
                    if not (predicted >= 0 and abs(predicted - item.coupling_f) <= budget):
                        raise mismatch()
            if evaluate_fringe_fit(replace(candidate, sections=complete), budget).diagnostics:
                raise mismatch()

        if largest_shift_ulps:
            # Every changed training design must still resolve both
            # recorded coefficients, even when it cannot explain a shift.
            training_adjusted = [other if section.role == TRAINING else section
                                 for section, other in zip(fit.sections, weighted)]
            alternate = fit_fringe_sections(training_adjusted, fit.model, budget)
            adjusted = replace(candidate, parameter_response_f_per_um=alternate.parameter_response_f_per_um)
            if evaluate_fringe_fit(adjusted, budget).diagnostics:
                raise mismatch()
            # Only measured last-bit differences may explain amplification.
            # A local rejection is final.
            if (not fit.diagnostics and largest_shift_ulps <= 4
                    and fit.condition_number * float_info.epsilon > _FIT_ROUNDOFF_RELATIVE_TOLERANCE):
                return alternate
        return fit

    return check


def _align_sensitive_fringe(saved: CalibrationFringeFitReport, fit: CalibrationFringeFitReport):
    """Check a sensitive pair in the training equations before aligning either coefficient."""
    result = fit.fit
    # After replaying observed weight differences, cap any remaining
    # cancellation at one epsilon times the local condition. This is a
    # screening limit, not a componentwise error bound for least squares.
    limit = result.condition_number * float_info.epsilon
    if result.status != result.ACCEPTED or limit <= _FIT_ROUNDOFF_RELATIVE_TOLERANCE:
        return
    # The reciprocal is the smallest singular value relative to the largest.
    # A last-bit change in that ratio can move the condition itself appreciably.
    condition = saved.fit.condition_number
    if (1 <= condition <= MAX_FRINGE_CONDITION_NUMBER
            and abs(1 / condition - 1 / result.condition_number) <= float_info.epsilon):
        result.condition_number = condition

    def align_pair(local: Union[CalibrationFringeFitResult, CalibrationFringeSensitivityLevel],
                   recorded: Union[CalibrationFringeFitResult, CalibrationFringeSensitivityLevel]):
        forward = local.edge_to_receiver_coefficient_f_per_um
        reverse = local.receiver_to_edge_coefficient_f_per_um
        other_forward = recorded.edge_to_receiver_coefficient_f_per_um
        other_reverse = recorded.receiver_to_edge_coefficient_f_per_um
        if not (isclose(forward, other_forward, rel_tol=limit) and isclose(reverse, other_reverse, rel_tol=limit)):
            return
        if not ((other_forward < forward and other_reverse > reverse)
                or (other_forward > forward and other_reverse < reverse)):
            return
        # Near-parallel columns can hide opposite changes, but a change in
        # just one coefficient is visible. Project the difference before
        # rounding the sums. Exclude the fixed overlap and end correction.
        max_change_f = 0.0
        for section in result.cross_sections:
            a, b = section.edge_to_receiver_weight, section.receiver_to_edge_weight
            change = abs(a * (other_forward - forward) + b * (other_reverse - reverse))
            # Four ULPs in the integral (#813) correspond to at most four
            # epsilons relative in the positive sum. Holdouts need not
            # cancel, but must still agree within ordinary replay precision.
            tolerance = 4 * float_info.epsilon if section.role == TRAINING else _FIT_ROUNDOFF_RELATIVE_TOLERANCE
            if change > tolerance * (a * forward + b * reverse):
                return
            max_change_f = max(max_change_f, change * section.evaluation_length_um)
        # Even the largest shift must fit inside the remaining residual
        # budget, including the validation samples of each refinement refit.
        worst_f = max(abs(sample.residual_f) for sample in local.validation_samples)
        if isinstance(local, CalibrationFringeFitResult):
            worst_f = max(worst_f, max(abs(sample.residual_f) for sample in local.training_samples),
                          max(abs(section.distributed_coupling_error_f) for section in local.cross_sections))
        else:
            worst_f = max(worst_f, local.max_abs_training_residual_f)
        if max_change_f > fit.residual_budget_f - worst_f:
            return
        local.edge_to_receiver_coefficient_f_per_um = other_forward
        local.receiver_to_edge_coefficient_f_per_um = other_reverse

    align_pair(result, saved.fit)
    for observed, supplied in zip(fit.refinement_sensitivity, saved.refinement_sensitivity):
        for level, saved_level in zip(observed.levels, supplied.levels):
            align_pair(level, saved_level)


def _align_length_parameters(saved: Union[CalibrationSidewallFitReport, CalibrationFringeFitReport],
                             fit: Union[CalibrationSidewallFitReport, CalibrationFringeFitReport], cap_scale_f: float):
    if isinstance(fit, CalibrationSidewallFitReport):
        parameters = ('coefficient_f', 'separation_offset_um')
        sections, saved_sections = fit.fit.gaps, saved.fit.gaps
    elif isinstance(fit, CalibrationFringeFitReport):
        _align_sensitive_fringe(saved, fit)
        parameters = ('edge_to_receiver_coefficient_f_per_um', 'receiver_to_edge_coefficient_f_per_um')
        sections, saved_sections = fit.fit.cross_sections, saved.fit.cross_sections
        # The arctangent integral can round differently across platforms.
        # The fixed area coefficient and overlap width still compare exactly.
        for section, supplied in zip(sections, saved_sections):
            _accept_roundoff(section, supplied, ('edge_to_receiver_weight', 'receiver_to_edge_weight'))
    else:
        raise NotImplementedError(f'Length fit replay comparison for {type(fit).__name__}')
    _accept_roundoff(fit.fit, saved.fit, (*parameters, 'condition_number'))
    for section, supplied in zip(sections, saved_sections):
        _accept_roundoff(section, supplied, ('distributed_coupling_f_per_um',
                                              'predicted_distributed_coupling_f_per_um',
                                              'length_fit_condition_number'))
        _accept_roundoff(section, supplied, ('end_correction_f', 'distributed_coupling_error_f'), scale=cap_scale_f)
    for observed, supplied in zip(fit.refinement_sensitivity, saved.refinement_sensitivity):
        for level, saved_level in zip(observed.levels, supplied.levels):
            _accept_roundoff(level, saved_level, parameters)


def _matches_replayed_fit(saved: FitReport, fit: FitReport) -> bool:
    # Normalize only arithmetic outputs. Case roles, signed values outside
    # roundoff, input metadata, diagnostics and the fit decision must still match.
    replayed = type(fit)()
    replayed.CopyFrom(fit)
    replayed.kpex_version = saved.kpex_version
    result = replayed.fit
    cap_scale_f = max(sample.solver_coupling_ab_f for sample in result.training_samples)
    if isinstance(replayed, (CalibrationSubstrateFitReport, CalibrationOverlapFitReport)):
        _align_rectangle_parameters(saved, replayed, cap_scale_f)
    elif isinstance(replayed, (CalibrationSidewallFitReport, CalibrationFringeFitReport)):
        _align_length_parameters(saved, replayed, cap_scale_f)
    else:
        raise NotImplementedError(f'Fit replay comparison for {type(fit).__name__}')
    for ours, theirs in ((result.training_samples, saved.fit.training_samples),
                         (result.validation_samples, saved.fit.validation_samples)):
        for observed, supplied in zip(ours, theirs):
            _accept_roundoff(observed, supplied, ('predicted_coupling_f', 'residual_f'),
                             scale=observed.solver_coupling_ab_f)
    for observed, supplied in zip(replayed.refinement_sensitivity, saved.refinement_sensitivity):
        for level, saved_level in zip(observed.levels, supplied.levels):
            _accept_roundoff(level, saved_level, ('max_abs_training_residual_f',), scale=cap_scale_f)
            for sample, saved_sample in zip(level.validation_samples, saved_level.validation_samples):
                _accept_roundoff(sample, saved_sample, ('predicted_coupling_f', 'residual_f', 'residual_change_f'),
                                 scale=sample.solver_coupling_ab_f)
    return replayed == saved
