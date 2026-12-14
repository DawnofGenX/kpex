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

"""Recompute published substrate fits from native evidence without solver execution."""

import tarfile
from pathlib import Path
from shutil import copyfile
from typing import TYPE_CHECKING, Sequence, Tuple

import pytest

from kpex.calibration.fit_evidence import read_verified_qualification
from kpex.calibration.qualification import charge_rows
from kpex.common.artifacts import read_message, sha256_file
from kpex_protobuf.kpex.calibration.coefficients_pb2 import SubstrateTarget
from kpex_protobuf.kpex.calibration.patterns_pb2 import PatternSetSpecification, TRAINING, VALIDATION
from kpex_protobuf.kpex.calibration.qualification_pb2 import (
    CalibrationQualificationCaseResult, CalibrationQualificationReport, CalibrationQualificationStatus,
    CalibrationQualificationStudy, CalibrationRefinementAxis, CalibrationRefinementResult,
)
from kpex_protobuf.kpex.calibration.solving_pb2 import CalibrationCollection
from kpex_protobuf.kpex.calibration.substrate_fit_pb2 import CalibrationSubstrateFitReport
from kpex_protobuf.kpex.calibration.workflow_pb2 import CalibrationWorkflowSpecification
from kpex_protobuf.kpex.result.capacitance_matrix_pb2 import CapacitanceDerivation
from tests.common.calibration_palace_evidence import PalaceRectangleEvidence, read_palace_matrices
from tests.common.numeric_assertions import approx

if TYPE_CHECKING:
    from klayout_pex_plugins.palace.protobuf.calibration_pb2 import CalibrationInput


ROOT = Path(__file__).resolve().parents[2] / 'examples/calibration/sky130-substrate'


def _check_evidence_digests(root: Path):
    for line in (root / 'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        digest, relative = line.split('  ', 1)
        assert sha256_file(root / relative) == digest, relative


def test_wide_pilot_replays_both_directions_at_order_two():
    root = ROOT / 'evidence/palace-wide-pilot'
    _check_evidence_digests(root)

    metadata = pytest.importorskip('klayout_pex_plugins.palace.protobuf.calibration_pb2')
    requested = read_message(ROOT / 'workflow-wide-palace.pb.json', CalibrationWorkflowSpecification())
    coarse, = (run for run in requested.runs if run.id == 'mesh-coarse')
    stopped = read_message(root / 'calibration-input.pb.json', metadata.CalibrationInput())
    probe = read_message(root / 'order-2/calibration-input.pb.json', metadata.CalibrationInput())
    expected = metadata.CalibrationControls()
    assert coarse.options.solver_controls.Unpack(expected)
    assert stopped.controls == expected
    assert stopped.controls.polynomial_order == 3
    # The separate diagnostic must not silently change the electrostatic problem.
    stopped.controls.polynomial_order = 2
    assert stopped == probe

    energy, charge = read_palace_matrices(root / 'order-2', 'subs')
    assert list(energy.conductor_ids) == list(charge.conductor_ids) == ['subs', 'A']
    # The energy result alone is symmetric. Both enclosing-charge directions
    # are needed to detect swapping the excitation and charge indices.
    for i, j, expected_af in [(0, 1, 9864.936370024465), (1, 0, 9790.684846792017)]:
        assert -charge_rows(energy)[i, j] == approx(9867.702054998e-18)
        assert -charge_rows(charge)[i, j] == approx(expected_af * 1e-18)


def _replay_pilot(refinement: Path, tmp_path: Path) -> CalibrationQualificationReport:
    with tarfile.open(refinement / 'collections.tar.xz', 'r:xz') as archive:
        archive.extractall(tmp_path, filter='data')
    study = copyfile(refinement / 'study.pb.json', tmp_path / 'study.pb.json')
    _, verified = read_verified_qualification(study, refinement / 'qualification.pb.json')
    assert verified.report.study.tolerance.absolute_floor_f == approx(2e-18)
    assert verified.report.study.tolerance.relative_tolerance == approx(0.02)
    return verified.report


def _check_refinements(report: CalibrationQualificationReport, case: CalibrationQualificationCaseResult,
                       reference: str, *, first_margin_passes: bool) -> CalibrationRefinementResult:
    assert case.status == CalibrationQualificationStatus.STABILIZED
    series = {axis.axis: axis for axis in case.refinements}
    assert set(series) == {CalibrationRefinementAxis.INITIAL_MESH_SIZE, CalibrationRefinementAxis.DOMAIN_MARGIN,
                           CalibrationRefinementAxis.EXTERIOR_PADDING, CalibrationRefinementAxis.LINEAR_SOLVER_TOLERANCE}
    # Each step checks the plate diagonal and both substrate directions for both derivations.
    for axis in series.values():
        assert axis.status == CalibrationQualificationStatus.STABILIZED
        assert all(len(step.entries) == 6 for step in axis.changes)
        if axis.axis != CalibrationRefinementAxis.DOMAIN_MARGIN:
            assert all(step.within_budget for step in axis.changes)
    padding = series[CalibrationRefinementAxis.EXTERIOR_PADDING]
    margin = series[CalibrationRefinementAxis.DOMAIN_MARGIN]
    assert [level.parameter_value for level in padding.levels] == [4, 8, 12, 16]
    assert [level.parameter_value for level in margin.levels] == [80000, 120000, 160000, 240000]
    assert [step.within_budget for step in margin.changes] == [first_margin_passes, True, True]

    # Keep placement probes and checks of other rectangles out of the study.
    assert len(report.study.collections) == 11
    assert {item.id for item in report.study.collections} == {
        level.collection_id for axis in series.values() for level in axis.levels}
    assert {axis.levels[-1].collection_id for axis in series.values()} == {reference}
    return margin


def _substrate_couplings(directory: Path) -> Tuple[float, float, float]:
    record, = read_message(directory / 'collection.pb.json', CalibrationCollection()).cases
    matrices = {item.derivation: item.native_matrix for item in record.evaluations}
    energy, charge = matrices[CapacitanceDerivation.FIELD_ENERGY], matrices[CapacitanceDerivation.SURFACE_CHARGE]
    assert list(energy.conductor_ids) == list(charge.conductor_ids) == ['subs', 'A']
    directed = charge_rows(charge)
    return -charge_rows(energy)[0, 1], -directed[0, 1], -directed[1, 0]


def _check_mesh_series(tmp_path: Path, case: CalibrationQualificationCaseResult, original: 'CalibrationInput',
                       expected: Sequence[Tuple[float, float, float, float]]):
    # Mesh scale, energy coupling, then subs <- A and A <- subs charge couplings in aF.
    mesh, = (r for r in case.refinements if r.axis == CalibrationRefinementAxis.INITIAL_MESH_SIZE)
    assert mesh.status == CalibrationQualificationStatus.STABILIZED
    assert len(mesh.changes) == 2
    assert all(step.within_budget and len(step.entries) == 6 for step in mesh.changes)
    for level, (scale, energy_af, subs_af, plate_af) in zip(mesh.levels, expected, strict=True):
        directory = tmp_path / 'collected' / level.collection_id
        inputs = directory / 'runs/cases' / case.case_id / 'inputs'
        receipt = read_message(inputs / 'calibration-input.pb.json', type(original)())
        assert receipt.controls.mesh_scale == scale
        receipt.controls.mesh_scale = original.controls.mesh_scale
        assert receipt.controls == original.controls
        assert receipt.domain == original.domain
        assert _substrate_couplings(directory) == approx(
            (energy_af * 1e-18, subs_af * 1e-18, plate_af * 1e-18))


def test_grounded_pilot_order_three_qualification(tmp_path: Path):
    root = ROOT / 'evidence/palace-grounded-pilot'
    _check_evidence_digests(root)
    metadata = pytest.importorskip('klayout_pex_plugins.palace.protobuf.calibration_pb2')
    report = _replay_pilot(root, tmp_path)
    case, = report.cases
    assert case.case_id == 'plate_6x8'
    margin = _check_refinements(report, case, 'plate_6x8--mesh-medium', first_margin_passes=False)
    # The first change fails on both directed couplings in both derivations.
    first = margin.changes[0]
    for entry in first.entries:
        coupling = entry.entry.charge_conductor_id != entry.entry.excitation_conductor_id
        assert (abs(entry.signed_delta_f) > entry.allowed_change_f) == coupling
    largest = max(abs(item.signed_delta_f) for item in margin.changes[-1].entries)
    assert largest == approx(39.50834e-18, rel=2e-7)

    # Keep the requested geometry and controls. Only the mesh scales change.
    requested = read_message(ROOT / 'workflow-palace.pb.json', CalibrationWorkflowSpecification())
    pattern, = (p for p in requested.patterns.patterns if p.id == case.case_id)
    del requested.patterns.patterns[:]
    requested.patterns.patterns.append(pattern)
    run = tmp_path / 'collected/plate_6x8--mesh-coarse/runs'
    assert read_message(run / 'preparation/patterns.json', PatternSetSpecification()) == requested.patterns
    coarse, = (stage for stage in requested.runs if stage.id == 'mesh-coarse')
    inputs = run / 'cases' / case.case_id / 'inputs'
    original = read_message(inputs / 'calibration-input.pb.json', metadata.CalibrationInput())
    controls = metadata.CalibrationControls()
    assert coarse.options.solver_controls.Unpack(controls)
    assert original.controls == controls
    assert controls.polynomial_order == 3
    _check_mesh_series(tmp_path, case, original, [
        (2, 2662.617959946, 2662.5985356074607, 2668.2804709235743),
        (1.75, 2661.047280724, 2661.107268658552, 2667.5595749923664),
        (1.5, 2660.60430427, 2660.738914378545, 2665.892006374265),
    ])

    # Only the endpoints were attempted for the other rectangles.
    # The larger plate reached the RSS guard on its second mesh.
    diagnostics = {
        'plate_6x8--med-surface-nearer': ('2661.160', '2661.259', '2666.792'),
        'plate_6x8--med-surface-farther': ('2660.736', '2660.842', '2660.967'),
        'plate_2x4--mesh-coarse': ('830.736', '830.768', '833.363'),
        'plate_2x4--mesh-medium': ('830.406', '830.370', '830.502'),
        'plate_6x12--mesh-coarse': ('3667.642', '3667.650', '3670.435'),
    }
    for stage, expected in diagnostics.items():
        values = _substrate_couplings(tmp_path / 'collected' / stage)
        assert tuple(f'{value * 1e18:.3f}' for value in values) == expected
    assert not (tmp_path / 'collected/plate_6x12--mesh-medium').exists()


def test_wide_pilot_order_two_qualification(tmp_path: Path):
    metadata = pytest.importorskip('klayout_pex_plugins.palace.protobuf.calibration_pb2')
    root = ROOT / 'evidence/palace-wide-pilot'
    refinement = root / 'refinement'
    report = _replay_pilot(refinement, tmp_path)
    case, = report.cases
    assert case.case_id == 'plate_16x16'
    margin = _check_refinements(report, case, 'p2-size-1p25', first_margin_passes=True)
    # Even a passing numerical step can exceed the separate 10 aF residual budget.
    largest = max(abs(item.signed_delta_f) for item in margin.changes[-1].entries)
    assert largest == approx(111.59105e-18, rel=1e-7)

    original = read_message(root / 'order-2/calibration-input.pb.json', metadata.CalibrationInput())
    expected = [(2, 9867.702054998, 9864.936370024465, 9790.684846792017),
                (1.5, 9858.765537374, 9854.969132968672, 9803.448265768091),
                (1.25, 9854.358980255, 9849.829545550365, 9800.414141739522)]
    _check_mesh_series(tmp_path, case, original, expected)

    for stage, expected_af in [('plate_36x36--mesh-coarse', 40594.09819),
                               ('plate_36x36--mesh-medium', 40571.44640),
                               ('p2-125-surface-nearer-repeat', 9855.33951),
                               ('p2-125-surface-farther', 9854.60684)]:
        energy, _, _ = _substrate_couplings(tmp_path / 'collected' / stage)
        assert energy == approx(expected_af * 1e-18, rel=1e-9)


def test_eight_rectangle_substrate_evidence_matches_published_fit():
    pytest.importorskip('klayout_pex_plugins.palace.options')
    root = ROOT / 'evidence/palace-eight-rectangles'
    _check_evidence_digests(root)
    workflow = read_message(root / 'workflow.pb.json', CalibrationWorkflowSpecification())
    study = read_message(root / 'study.pb.json', CalibrationQualificationStudy())
    qualification = read_message(root / 'qualification.pb.json', CalibrationQualificationReport())
    report = read_message(root / 'fit-substrate.pb.json', CalibrationSubstrateFitReport())
    assert qualification.study == study
    assert qualification.study_sha256 == report.study_sha256 == sha256_file(root / 'study.pb.json')
    assert report.qualification_sha256 == sha256_file(root / 'qualification.pb.json')
    assert study.tolerance.absolute_floor_f == approx(2e-18)
    assert study.tolerance.relative_tolerance == approx(0.02)
    assert report.residual_budget_f == approx(1e-17)
    # Numerically stable fields do not make an inadequate coefficient fit pass.
    # Preserve the rejection rather than widening its budget to the observed error.
    assert report.fit.status == report.fit.REJECTED
    assert any("Case 'plate_5x6' exceeds" in message for message in report.fit.diagnostics)
    assert len(study.collections) == 64
    assert len(qualification.cases) == 8
    assert all(case.status == CalibrationQualificationStatus.STABILIZED for case in qualification.cases)
    assert report.target.substrate.layer.canonical_layer == 'met1'
    assert set(report.target.substrate.parameters) == {SubstrateTarget.AREA, SubstrateTarget.PERIMETER}
    assert len(report.fit.training_samples) == 6
    assert {s.case_id for s in report.fit.validation_samples} == {'plate_3x9', 'plate_5x6'}
    assert set(report.case_technologies) == {case.case_id for case in qualification.cases}

    native = PalaceRectangleEvidence.read(root, workflow, pair=('A', 'subs'), reference_conductor='subs')
    couplings = native.couplings

    def displayed(value: float) -> str:
        # Six-decimal aF report precision avoids BLAS last-bit differences.
        # Raw couplings below retain the default tight Farad comparison.
        return f'{value / 1e-18:.6f}'

    # Preserve the measured direction and substrate identity, not only the
    # unordered set of diagnostic fit errors, which would hide a transpose.
    assert displayed(couplings['plate_6x8', 'reference', 'charge-ab']) == '2766.925960'
    assert displayed(couplings['plate_6x8', 'reference', 'charge-ba']) == '2765.544468'

    reference = native.fit('reference')
    assert displayed(reference.area_coupling_f_per_um2) == displayed(report.fit.area_capacitance_f_per_um2)
    assert displayed(reference.perimeter_coupling_f_per_um) == displayed(report.fit.perimeter_capacitance_f_per_um)
    assert displayed(reference.constant_offset_f) == displayed(report.fit.constant_offset_f)
    for sample in (*report.fit.training_samples, *report.fit.validation_samples):
        assert couplings[sample.case_id, 'reference', 'energy'] == approx(sample.solver_coupling_ab_f)
        assert displayed(reference.predictions_f[sample.case_id]) == displayed(sample.predicted_coupling_f)

    sensitivity_errors = []
    for refinement in report.refinement_sensitivity:
        for level in refinement.levels:
            native_level = next(item for case_refinement in qualification.cases[0].refinements
                                if case_refinement.axis == refinement.axis for item in case_refinement.levels
                                if item.parameter_value * (float(workflow.patterns.grid_um)
                                    if refinement.axis == CalibrationRefinementAxis.DOMAIN_MARGIN else 1)
                                == level.parameter_value)
            stage = native_level.collection_id.split('--', 1)[1]
            fit = native.fit(stage)
            assert displayed(fit.area_coupling_f_per_um2) == displayed(level.area_capacitance_f_per_um2)
            assert displayed(fit.perimeter_coupling_f_per_um) == displayed(level.perimeter_capacitance_f_per_um)
            residuals = {p.id: fit.predictions_f[p.id] - couplings[p.id, stage, 'energy'] for p in native.patterns}
            assert displayed(max(abs(residuals[p.id]) for p in native.patterns if p.role == TRAINING)) == displayed(
                level.max_abs_training_residual_f)
            for sample in level.validation_samples:
                assert displayed(residuals[sample.case_id]) == displayed(sample.residual_f)
                sensitivity_errors.append(abs(sample.residual_f))

    diagnostic_errors = []
    for stage in ('reference', 'surface-nearer', 'surface-farther'):
        for measurement in ('energy', 'charge-ab', 'charge-ba'):
            fit = native.fit(stage, measurement)
            diagnostic_errors.extend(abs(fit.predictions_f[p.id] - couplings[p.id, stage, measurement])
                                     for p in native.patterns if p.role == VALIDATION)
    assert displayed(report.fit.area_capacitance_f_per_um2) == '30.149892'
    assert displayed(report.fit.perimeter_capacitance_f_per_um) == '42.103087'
    assert displayed(report.fit.constant_offset_f) == '129.456303'
    assert displayed(max(abs(s.residual_f) for s in report.fit.training_samples)) == '11.061444'
    assert [displayed(s.residual_f) for s in report.fit.validation_samples] == ['-7.324868', '-15.709381']
    assert displayed(max(sensitivity_errors)) == '16.625118'
    assert displayed(max(diagnostic_errors)) == '16.551549'


def test_fitted_substrate_area_exceeds_nominal_parallel_plate_bound():
    # Independent series-capacitor physics checks the interpretation of a fitted
    # coefficient. It needs only retained schemas, not meshing or a solver plugin.
    from kpex_protobuf.kpex.pex25d.pex25d_scene_pb2 import PEX25DScene
    from kpex_protobuf.kpex.pex25d.pex25d_units_pb2 import Units

    root = ROOT / 'evidence/palace-eight-rectangles'
    scene = PEX25DScene.FromString((root / 'reference-scene.pex25d.scene.pb').read_bytes())
    assert scene.units.length == Units.LENGTH_UNIT_UM
    grid = scene.units.grid_numerator / scene.units.grid_denominator
    layers = {layer.name: layer for layer in scene.layers}
    dielectrics = {dielectric.name: dielectric for dielectric in scene.dielectrics}
    assert {region.layer for conductor in scene.conductors for region in conductor.regions} == {'met1'}
    height = (layers['met1'].zlow - scene.ground_plane.zhigh) * grid
    lint = dielectrics['lint'].thickness_on_field * grid
    thicknesses = (
        (layers['poly'].zlow - scene.ground_plane.zhigh) * grid,
        (layers['li1'].zlow - layers['poly'].zlow) * grid,
        lint,
        (layers['met1'].zlow - layers['li1'].zlow) * grid - lint,
    )
    epsilon_0_af_per_um = 8.8541878128
    permittivities = [dielectrics[name].permittivity for name in ('fox', 'psg', 'lint', 'nild2')]
    nominal = epsilon_0_af_per_um / sum(t / k for t, k in zip(thicknesses, permittivities))
    upper_k = max(permittivities[0], permittivities[1], permittivities[3])
    upper = epsilon_0_af_per_um / ((height - lint) / upper_k + lint / permittivities[2])
    assert sum(thicknesses) == approx(height)
    assert height == approx(1.4761)
    assert f'{nominal:.6f}' == '25.385140'
    assert f'{upper:.6f}' == '28.310146'
    report = read_message(root / 'fit-substrate.pb.json', CalibrationSubstrateFitReport())
    assert report.fit.area_capacitance_f_per_um2 / 1e-18 > upper > nominal
    assert report.fit.status == report.fit.REJECTED
    # The fit report retains the rectangle dimensions without solver-specific
    # controls, so this physical bound must also run in core-only installations.
    ratios = [s.width_um / height for s in report.fit.training_samples]
    fractions = [report.fit.area_capacitance_f_per_um2 * s.width_um * s.length_um / s.solver_coupling_ab_f
                 for s in report.fit.training_samples]
    assert f'{min(ratios):.2f}' == '1.35'
    assert f'{max(ratios):.2f}' == '4.06'
    assert f'{min(fractions):.0%}' == '28%'
    assert f'{max(fractions):.0%}' == '57%'
