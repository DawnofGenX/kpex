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

"""Replay fitted overlap evidence before proposing ordered fringe rows."""

from copy import deepcopy
import math
from pathlib import Path
from typing import Tuple
from unittest.mock import patch

import pytest

from kpex.calibration.qualification import QualificationEvaluation
from kpex.calibration.fit_evidence import read_verified_qualification, validation_coordinates
from kpex.calibration.fit_replay import _matches_replayed_fit, replay_overlap_input
from kpex.calibration.fringe_fit import FringeGeometry, FringeModel
from kpex.calibration.fringe_report import build_fringe_fit, fit_qualified_fringe
from kpex.calibration.overlap_dependency import OverlapDependencyError, checked_overlap_input
from kpex.calibration.overlap_report import fit_qualified_overlap
from kpex.calibration.rectangle_report import RectangleFitFamily
from kpex.common.artifacts import read_message, sha256_file, write_message
from kpex.kpex_cli import KpexCLI
from kpex.pdk_config import PDK
from kpex_protobuf.kpex.calibration.candidate_pb2 import CalibrationCandidateReport
from kpex_protobuf.kpex.calibration.coefficients_pb2 import LayerProfileBinding
from kpex_protobuf.kpex.calibration.fit_pb2 import CalibrationFitInput
from kpex_protobuf.kpex.calibration.fringe_fit_pb2 import CalibrationFringeFitReport
from kpex_protobuf.kpex.calibration.overlap_fit_pb2 import CalibrationOverlapFitReport
from tests.common.calibration_candidate import (
    RectangleEvidence, export_candidate, make_rectangle_evidence, write_candidate_specification,
)
from tests.common.calibration_fringe import nominal_fringe_evidence, reference_weights
from tests.common.cli_runner import run_cli
from tests.common.numeric_assertions import approx


@pytest.fixture(scope='module')
def overlap_prior(tmp_path_factory: pytest.TempPathFactory) -> RectangleEvidence:
    return make_rectangle_evidence(tmp_path_factory.mktemp('overlap-prior'), RectangleFitFamily.OVERLAP,
                                   Path(PDK.SKY130A.config.tech_catalog_path))


@pytest.fixture(scope='module')
def proposed_fringe(tmp_path_factory: pytest.TempPathFactory) -> Tuple[Path, Path]:
    return nominal_fringe_evidence(tmp_path_factory.mktemp('fringe-using-proposed-overlap'), overlap_af=100)


def _fit_with_overlap_input(study_path: Path, qualification: Path, dependency: Path, output: Path,
                            budget_f: float = 1e-17
                            ) -> Tuple[int, str]:
    return run_cli(KpexCLI().main, [
        'kpex', 'calibrate', 'fit-fringe', '--study', str(study_path), '--qualification', str(qualification),
        '--validation-offsets-um', '0.8', '--residual-budget-f', str(budget_f), '--overlap-input', str(dependency),
        '--out-dir', str(output),
    ])


def test_refit_fringe_against_replayed_overlap_without_changing_fields(
        overlap_prior: RectangleEvidence, proposed_fringe: Tuple[Path, Path], tmp_path: Path):
    study_path, qualification = proposed_fringe
    dependency = write_message(tmp_path / 'input.pb.json', overlap_prior.entry(tmp_path))
    sources = (*proposed_fringe, overlap_prior.study, overlap_prior.qualification, overlap_prior.fit, dependency)
    before = [sha256_file(path) for path in sources]
    output = tmp_path / 'fit'
    code, message = _fit_with_overlap_input(study_path, qualification, dependency, output)
    assert code == 0, message
    report = read_message(output / 'fit-fringe.pb.json', CalibrationFringeFitReport())
    assert report.overlap_dependency.study_sha256 == before[2]
    assert report.overlap_dependency.qualification_sha256 == before[3]
    assert report.overlap_dependency.fit_sha256 == before[4]
    assert report.study_sha256 == before[0] and report.qualification_sha256 == before[1]
    assert report.overlap_coefficient_f_per_um2 == approx(100e-18)
    assert report.fit.edge_to_receiver_coefficient_f_per_um == approx(40e-18, rel=1e-12)
    assert report.fit.receiver_to_edge_coefficient_f_per_um == approx(70e-18, rel=1e-12)
    for item in report.fit.validation_samples:
        assert item.predicted_coupling_f == approx(item.solver_coupling_ab_f, rel=1e-12)
    assert [sha256_file(path) for path in sources] == before

    _, nominal = fit_qualified_fringe(study_path, qualification, tmp_path / 'nominal', 1e-17, ('0.8',))
    assert not nominal.HasField('overlap_dependency')
    assert nominal.overlap_coefficient_f_per_um2 == approx(147.57e-18)
    assert nominal.fit.status == nominal.fit.REJECTED


def test_changing_overlap_input_while_replaying_fringe_aborts_publication(
        overlap_prior: RectangleEvidence, proposed_fringe: Tuple[Path, Path], tmp_path: Path):
    dependency = write_message(tmp_path / 'input.pb.json', overlap_prior.entry(tmp_path))
    output = tmp_path / 'fringe'

    def read_fringe(study: Path, qualification: Path) -> Tuple[str, QualificationEvaluation]:
        with dependency.open('ab') as stream:
            stream.write(b'\n')
        return read_verified_qualification(study, qualification)

    with patch('kpex.calibration.fringe_report.read_verified_qualification', side_effect=read_fringe):
        code, message = _fit_with_overlap_input(*proposed_fringe, dependency, output)
    assert code != 0 and 'specification changed' in message
    assert not output.exists()


def test_rejected_overlap_prior_fails_without_writing_a_fringe_report(
        overlap_prior: RectangleEvidence, proposed_fringe: Tuple[Path, Path], tmp_path: Path):
    study_path, qualification = overlap_prior.study, overlap_prior.qualification
    fit, overlap = fit_qualified_overlap(study_path, qualification, tmp_path / 'rejected-overlap', 5e-19)
    assert overlap.fit.status == overlap.fit.REJECTED
    dependency = write_message(tmp_path / 'input.pb.json', overlap_prior.entry(tmp_path, fit))
    output = tmp_path / 'fringe'
    code, message = _fit_with_overlap_input(*proposed_fringe, dependency, output)
    assert code != 0 and 'requires an accepted overlap fit input' in message
    assert not output.exists()


@pytest.mark.parametrize('fit_input, expected', [
    (CalibrationFitInput(substrate_fit_path='unused.pb.json', study_path='unused.pb.json',
                         qualification_path='unused.pb.json'), 'requires an overlap fit input'),
    (CalibrationFitInput(overlap_fit_path='unused.pb.json'), 'requires fit, study and qualification paths'),
])
def test_bad_overlap_input_fails_before_reading_any_study(
        tmp_path: Path, fit_input: CalibrationFitInput, expected: str):
    dependency = write_message(tmp_path / 'input.pb.json', fit_input)
    output = tmp_path / 'fit'
    code, message = _fit_with_overlap_input(tmp_path / 'missing-study.pb.json',
                                           tmp_path / 'missing-qualification.pb.json', dependency, output)
    assert code != 0 and expected in message
    assert not output.exists()


@pytest.mark.parametrize('change', ['reversed row', 'physical stack', 'nominal dataset'])
def test_overlap_prior_must_match_the_fringe_binding_and_nominal_selection(
        overlap_prior: RectangleEvidence, proposed_fringe: Tuple[Path, Path], tmp_path: Path, change: str):
    dependency = write_message(tmp_path / 'input.pb.json', overlap_prior.entry(tmp_path))
    overlap_input = checked_overlap_input(replay_overlap_input(dependency))
    digest, evaluation = read_verified_qualification(*proposed_fringe)
    if change == 'reversed row':
        # Exercise the dependency matcher directly: qualification itself
        # would already reject a reversed fixed binding in the fringe study.
        reversed_target = LayerProfileBinding()
        reversed_target.CopyFrom(overlap_input.report.target.overlap.top)
        overlap_input.report.target.overlap.top.CopyFrom(overlap_input.report.target.overlap.bottom)
        overlap_input.report.target.overlap.bottom.CopyFrom(reversed_target)
        message = 'ordered layer/profile binding'
    else:
        case = evaluation.report.cases[-1]
        if change == 'physical stack':
            case.technology.physical_stack_sha256 = 'f' * 64
        else:
            case.technology.selection.datasets.capacitance.sha256 = 'f' * 64
        message = 'same nominal technology and physical stack'
    with pytest.raises(OverlapDependencyError, match=message):
        build_fringe_fit(evaluation, digest, 1e-17, validation_coordinates(('0.8',), 'Validation offsets'),
                         overlap_input=overlap_input)


@pytest.fixture(scope='module')
def dependent_fit(proposed_fringe: Tuple[Path, Path], overlap_prior: RectangleEvidence,
                  tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp('dependent-fit')
    dependency = write_message(root / 'input.pb.json', overlap_prior.entry(root))
    path, report = fit_qualified_fringe(*proposed_fringe, root / 'fit', 1e-17, ('0.8',), overlap_input_path=dependency)
    assert report.fit.status == report.fit.ACCEPTED, list(report.fit.diagnostics)
    return path


def _fringe_entry(fit: Path, evidence: Tuple[Path, Path]) -> CalibrationFitInput:
    study, qualification = evidence
    return CalibrationFitInput(fringe_fit_path=str(fit), study_path=str(study), qualification_path=str(qualification))


@pytest.fixture(scope='module')
def sensitive_fringe(overlap_prior: RectangleEvidence, tmp_path_factory: pytest.TempPathFactory
                     ) -> Tuple[CalibrationFitInput, Path]:
    # Only one training section distinguishes the directions, by one grid step.
    root = tmp_path_factory.mktemp('sensitive-fringe')
    evidence = nominal_fringe_evidence(root, overlap_af=100, cross_sections=(
        (0.5, 0.5001, 0.2), (0.5, 0.5, 0.5), (1, 1, -0.5), (1.5, 2.5, 0.8),
    ))
    area = read_message(overlap_prior.fit, CalibrationOverlapFitReport())
    area.fit.area_coupling_f_per_um2 = 100 * 1e-18
    upstream = write_message(root / 'area.pb.json', area)
    dependency = write_message(root / 'input.pb.json', overlap_prior.entry(root, upstream))
    code, message = _fit_with_overlap_input(*evidence, dependency, root / 'fit', budget_f=1e-22)
    assert code == 0, message
    return _fringe_entry(root / 'fit/fit-fringe.pb.json', evidence), upstream


def test_export_replays_sensitive_fringe_after_four_ulp_weight_change(
        sensitive_fringe: Tuple[CalibrationFitInput, Path], overlap_prior: RectangleEvidence, tmp_path: Path):
    fringe, upstream = sensitive_fringe
    saved = read_message(Path(fringe.fringe_fit_path), CalibrationFringeFitReport())
    assert saved.fit.status == saved.fit.ACCEPTED
    assert saved.fit.condition_number == approx(36460.2008357, rel=1e-9)
    basis = FringeModel.basis

    def rounded_basis(model: FringeModel, geometry: FringeGeometry) -> Tuple[float, float, float]:
        forward, reverse, width = basis(model, geometry)
        if geometry == FringeGeometry(0.5, 0.5, 0.5):
            return (math.nextafter(forward, 0, steps=4), math.nextafter(reverse, 0, steps=4), width)
        return forward, reverse, width

    output = tmp_path / 'export'
    specification = write_candidate_specification(output, fringe, overlap_prior.entry(tmp_path, upstream))
    with patch.object(FringeModel, 'basis', rounded_basis):
        code, message = export_candidate(specification, overlap_prior.source, output)
    assert code == 0, message
    review = read_message(output / 'review/candidate.pb.json', CalibrationCandidateReport()).fits[0]
    assert review.fringe.overlap_dependency.fit_sha256 == sha256_file(upstream)
    assert [row.candidate_coefficients.sideoverlap.capacitance_af_per_um for row in review.rows] == [
        saved.fit.edge_to_receiver_coefficient_f_per_um / 1e-18,
        saved.fit.receiver_to_edge_coefficient_f_per_um / 1e-18,
    ]


def test_sensitive_fringe_replays_measured_platform_differences(sensitive_fringe: Tuple[CalibrationFitInput, Path]):
    # Use the measured pairs from #813 independently of the test host's math libraries.
    fringe, _ = sensitive_fringe
    linux = read_message(Path(fringe.fringe_fit_path), CalibrationFringeFitReport())
    mac = deepcopy(linux)
    for report, condition, forward, reverse in (
        (linux, 36460.20083567224, 3.9999999999833935e-17, 7.000000000016614e-17),
        (mac, 36460.20083569766, 3.999999999975423e-17, 7.000000000024578e-17),
    ):
        report.fit.condition_number = condition
        for result in [report.fit, *(level for axis in report.refinement_sensitivity for level in axis.levels)]:
            result.edge_to_receiver_coefficient_f_per_um = forward
            result.receiver_to_edge_coefficient_f_per_um = reverse
    assert _matches_replayed_fit(mac, linux)
    assert _matches_replayed_fit(linux, mac)


def test_sensitive_fringe_roundoff_needs_residual_budget(sensitive_fringe: Tuple[CalibrationFitInput, Path]):
    fringe, _ = sensitive_fringe
    local = read_message(Path(fringe.fringe_fit_path), CalibrationFringeFitReport())
    saved = deepcopy(local)
    # This shift cancels in the symmetric sections but moves the held-out
    # prediction. Repeat with no room left in the residual budget.
    saved.fit.edge_to_receiver_coefficient_f_per_um += 8e-29
    saved.fit.receiver_to_edge_coefficient_f_per_um -= 8e-29
    assert _matches_replayed_fit(saved, local)
    for report in (saved, local):
        report.fit.validation_samples[-1].residual_f = report.residual_budget_f
    assert not _matches_replayed_fit(saved, local)


@pytest.mark.parametrize('factor, matches', [(0.99, True), (1.01, False)])
def test_well_conditioned_fringe_keeps_relative_limit(dependent_fit: Path, factor: float, matches: bool):
    local = read_message(dependent_fit, CalibrationFringeFitReport())
    saved = deepcopy(local)
    saved.fit.edge_to_receiver_coefficient_f_per_um *= 1 + factor * 1e-12
    assert _matches_replayed_fit(saved, local) == matches


@pytest.mark.parametrize('change', [
    'one direction', 'refinement', 'unequal shifts', 'excessive cancellation', 'conditioning',
    'missing', 'nonfinite', 'status', 'residual',
])
def test_sensitive_fringe_rejects_altered_evidence(sensitive_fringe: Tuple[CalibrationFitInput, Path], change: str):
    fringe, _ = sensitive_fringe
    original = read_message(Path(fringe.fringe_fit_path), CalibrationFringeFitReport())
    altered = deepcopy(original)
    fit = altered.fit
    # Even small opposite edits can change the total. Conversely, a pair
    # that cancels well can exceed the condition-based coefficient bound.
    if change == 'one direction':
        fit.edge_to_receiver_coefficient_f_per_um *= 1 + 2e-12
    elif change == 'refinement':
        altered.refinement_sensitivity[0].levels[0].receiver_to_edge_coefficient_f_per_um *= 1 - 2e-12
    elif change == 'unequal shifts':
        fit.edge_to_receiver_coefficient_f_per_um *= 1 + 2e-12
        fit.receiver_to_edge_coefficient_f_per_um *= 1 - 2e-12
    elif change == 'excessive cancellation':
        # 3.3e-28 / 40e-18 is just above 36460 times binary64 epsilon.
        fit.edge_to_receiver_coefficient_f_per_um += 3.3e-28
        fit.receiver_to_edge_coefficient_f_per_um -= 3.3e-28
    elif change == 'conditioning':
        fit.condition_number *= 1 + 1e-9
    elif change == 'missing':
        fit.ClearField('edge_to_receiver_coefficient_f_per_um')
    elif change == 'nonfinite':
        fit.receiver_to_edge_coefficient_f_per_um = math.inf
    elif change == 'status':
        fit.status = fit.REJECTED
    else:
        fit.validation_samples[0].residual_f = 2 * original.residual_budget_f
    assert not _matches_replayed_fit(altered, original)


@pytest.mark.parametrize('upstream_first', [False, True])
def test_export_replays_fringe_against_proposed_overlap(
        dependent_fit: Path, proposed_fringe: Tuple[Path, Path], overlap_prior: RectangleEvidence,
        tmp_path: Path, upstream_first: bool):
    output = tmp_path / 'export'
    fringe = _fringe_entry(dependent_fit, proposed_fringe)
    overlap = overlap_prior.entry(tmp_path)
    order = (overlap, fringe) if upstream_first else (fringe, overlap)
    specification = write_candidate_specification(output, *order)
    code, message = export_candidate(specification, overlap_prior.source, output)
    assert code == 0, message
    report = read_message(output / 'review/candidate.pb.json', CalibrationCandidateReport())
    assert [entry.input for entry in report.fits] == list(order)
    review = report.fits[1 if upstream_first else 0]
    assert review.fringe.overlap_dependency.fit_sha256 == sha256_file(overlap_prior.fit)
    assert review.fringe.overlap_coefficient_f_per_um2 == approx(100e-18)
    assert [row.candidate_coefficients.sideoverlap.capacitance_af_per_um for row in review.rows] == approx(
        [40, 70], rel=1e-12)
    # This geometry has both area and two fringe terms. Reusing the nominal
    # area coefficient would also give the wrong arctangent weights.
    partial = next(case for case in review.holdout_comparisons if case.case.id == 'section2_length6')
    ab, = (item for item in partial.couplings
           if (item.entry.charge_conductor_id, item.entry.excitation_conductor_id) == ('A', 'B'))
    forward, reverse, width = reference_weights(2, 1, -0.5, overlap_af=100)
    assert ab.candidate_coupling_f == approx(6e-18 * (40 * forward + 70 * reverse + 100 * width), rel=1e-12)


@pytest.mark.parametrize('upstream', [True, False])
def test_stale_evidence_identifies_the_declared_input_and_its_targets(
        dependent_fit: Path, proposed_fringe: Tuple[Path, Path], overlap_prior: RectangleEvidence,
        tmp_path: Path, upstream: bool):
    # The overlap is replayed first even though it is listed second. Pair
    # one fit with the other study to fail before the fit is recomputed.
    output = tmp_path / 'export'
    fringe = _fringe_entry(dependent_fit, proposed_fringe)
    overlap = overlap_prior.entry(tmp_path)
    if upstream:
        overlap.study_path = fringe.study_path
    else:
        fringe.study_path = overlap.study_path
    specification = write_candidate_specification(output, fringe, overlap)
    code, message = export_candidate(specification, overlap_prior.source, output)
    assert code != 0 and 'does not reference the supplied qualification and study digests' in message
    if upstream:
        assert f"Candidate fit input 2 ('{overlap.overlap_fit_path}')" in message
        assert "target 'overlap'" in message
    else:
        assert f"Candidate fit input 1 ('{fringe.fringe_fit_path}')" in message
        assert "targets 'up' and 'down'" in message
    assert not output.exists()


def test_verified_overlap_roundoff_preserves_the_exact_fixed_input(
        overlap_prior: RectangleEvidence, proposed_fringe: Tuple[Path, Path], tmp_path: Path):
    # Simulate another platform's last bits. Four ULPs keep the difference
    # observable through conversion to the table's aF/µm² and back.
    saved = read_message(overlap_prior.fit, CalibrationOverlapFitReport())
    area = saved.fit.area_coupling_f_per_um2
    saved.fit.area_coupling_f_per_um2 = math.nextafter(area, math.inf, steps=4)
    table_value = saved.fit.area_coupling_f_per_um2 / 1e-18
    assert table_value * 1e-18 != (area / 1e-18) * 1e-18
    fit = write_message(tmp_path / 'recorded.pb.json', saved)
    overlap = overlap_prior.entry(tmp_path, fit)
    dependency = write_message(tmp_path / 'input.pb.json', overlap)
    code, message = _fit_with_overlap_input(*proposed_fringe, dependency, tmp_path / 'refit')
    assert code == 0, message
    path = tmp_path / 'refit/fit-fringe.pb.json'
    refit = read_message(path, CalibrationFringeFitReport())
    assert refit.overlap_coefficient_f_per_um2 == table_value * 1e-18
    assert refit.overlap_dependency.fit_sha256 == sha256_file(fit)

    output = tmp_path / 'export'
    fringe = _fringe_entry(path, proposed_fringe)
    code, message = export_candidate(write_candidate_specification(output, fringe, overlap), overlap_prior.source, output)
    assert code == 0, message
    report = read_message(output / 'review/candidate.pb.json', CalibrationCandidateReport())
    dependent, upstream = report.fits
    assert upstream.rows[0].candidate_coefficients.overlap.area_capacitance_af_per_um2 == table_value
    assert dependent.fringe.overlap_coefficient_f_per_um2 == refit.overlap_coefficient_f_per_um2


def test_export_accepts_roundoff_in_both_directional_weights(
        dependent_fit: Path, proposed_fringe: Tuple[Path, Path], overlap_prior: RectangleEvidence,
        tmp_path: Path):
    # The same fringe integral differed by four ULPs on macOS and Linux.
    saved = read_message(dependent_fit, CalibrationFringeFitReport())
    section = saved.fit.cross_sections[0]
    section.edge_to_receiver_weight = math.nextafter(section.edge_to_receiver_weight, math.inf, steps=4)
    section.receiver_to_edge_weight = math.nextafter(section.receiver_to_edge_weight, -math.inf, steps=4)
    # Exercise both sides of the 1e-12 relative tolerance with the rejection cases below.
    saved.fit.cross_sections[1].edge_to_receiver_weight *= 1 + 0.99e-12
    saved.fit.cross_sections[1].receiver_to_edge_weight *= 1 - 0.99e-12
    path = write_message(tmp_path / 'recorded.pb.json', saved)
    fringe = _fringe_entry(path, proposed_fringe)
    output = tmp_path / 'export'
    specification = write_candidate_specification(output, fringe, overlap_prior.entry(tmp_path))
    code, message = export_candidate(specification, overlap_prior.source, output)
    assert code == 0, message


@pytest.mark.parametrize('change', [
    'missing', 'equivalent', 'study digest', 'fixed value', 'overlap width', 'edge weight', 'receiver weight',
])
def test_export_rejects_inconsistent_fringe_evidence(
        dependent_fit: Path, proposed_fringe: Tuple[Path, Path], overlap_prior: RectangleEvidence,
        tmp_path: Path, change: str):
    output = tmp_path / 'export'
    fringe = _fringe_entry(dependent_fit, proposed_fringe)
    entries = [fringe]
    diagnostic = 'require the exact overlap fit'
    if change == 'equivalent':
        # The same numerical result under a different evidence hash must
        # not silently replace the source used by the dependent fit.
        other = tmp_path / 'other.pb.json'
        other.write_bytes(overlap_prior.fit.read_bytes() + b'\n')
        entries.append(overlap_prior.entry(tmp_path, other))
    elif change != 'missing':
        altered = read_message(dependent_fit, CalibrationFringeFitReport())
        diagnostic = 'differs from the replayed fit'
        if change == 'study digest':
            altered.overlap_dependency.study_sha256 = 'f' * 64
            diagnostic = 'inconsistent evidence digests'
        elif change == 'fixed value':
            altered.overlap_coefficient_f_per_um2 = math.nextafter(altered.overlap_coefficient_f_per_um2, math.inf)
        elif change == 'overlap width':
            section = next(item for item in altered.fit.cross_sections if item.overlap_width_um > 0)
            section.overlap_width_um = math.nextafter(section.overlap_width_um, math.inf)
        elif change == 'edge weight':
            altered.fit.cross_sections[0].edge_to_receiver_weight *= 1 + 1.01e-12
        else:
            altered.fit.cross_sections[0].receiver_to_edge_weight *= 1 - 1.01e-12
        fringe.fringe_fit_path = str(write_message(tmp_path / 'altered.pb.json', altered))
        entries.append(overlap_prior.entry(tmp_path))
    specification = write_candidate_specification(output, *entries)
    code, message = export_candidate(specification, overlap_prior.source, output)
    assert code == 2 and diagnostic in message, message
    assert not output.exists()
