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

"""Check published native study evidence without meshing or invoking a solver."""

from itertools import takewhile
import json
from pathlib import Path
from shutil import copyfile
import tarfile
from typing import Tuple

import numpy as np
import pytest

from kpex.calibration.fit_evidence import read_verified_qualification
from kpex.common.artifacts import read_message, sha256_file, verify_artifacts
from kpex.plugin.calibration_registry import CalibrationBackendRegistry
from kpex_protobuf.kpex.calibration.overlap_fit_pb2 import CalibrationOverlapFitReport
from kpex_protobuf.kpex.calibration.patterns_pb2 import PatternSetSpecification, TRAINING, VALIDATION
from kpex_protobuf.kpex.calibration.qualification_pb2 import (
    CalibrationQualificationCaseResult, CalibrationQualificationReport, CalibrationQualificationStatus,
    CalibrationQualificationStudy, CalibrationRefinementAxis, CalibrationRefinementResult,
)
from kpex_protobuf.kpex.calibration.solving_pb2 import CalibrationRunCheckpoint
from kpex_protobuf.kpex.calibration.workflow_pb2 import CalibrationWorkflowSpecification
from kpex_protobuf.kpex.result.capacitance_matrix_pb2 import FIELD_ENERGY, SURFACE_CHARGE
from kpex_protobuf.kpex.result.solver_execution_pb2 import SolverExecution
from tests.common.calibration_palace_evidence import PalaceRectangleEvidence
from tests.common.numeric_assertions import approx


ROOT = Path(__file__).resolve().parents[2] / 'examples/calibration/sky130-overlap'
PILOT = ROOT / 'evidence/palace-grounded-pilot'
PILOT_28UM = ROOT / 'evidence/palace-28um'
COMMON_MESH = ROOT / 'evidence/palace-common-mesh'
NATIVE_CSV = ('terminal-C.csv', 'terminal-V.csv', 'surface-F.csv')


def _unpack_collections(evidence: Path, root: Path):
    with tarfile.open(evidence / 'collections.tar.xz', 'r:xz') as archive:
        archive.extractall(root, filter='data')


@pytest.fixture(scope='module')
def pilot_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp('grounded-pilot')
    # The 28 µm study reuses the first pilot's physical margin series.
    for evidence in (PILOT, PILOT_28UM):
        _unpack_collections(evidence, root)
    return root


def _pilot_matrices(post: Path) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    energy, volts, flux = (np.loadtxt(post / name, skiprows=1, delimiter=',', encoding='utf-8')
                           for name in NATIVE_CSV)
    for data in (energy, volts, flux):
        assert list(data[:, 0]) == [1, 2, 3]
    # CSV rows are excitations. Divide by the actual voltage of each
    # excitation before transposing to charge rows.
    return energy[:, 1:], (flux[:, 1:4] / volts[:, 1:]).T, (flux[:, 4:] / volts[:, 1:]).T


def _charge_errors(energy: np.ndarray, charge: np.ndarray) -> Tuple[float, float]:
    reciprocity = np.maximum(2e-18, 0.02 * np.maximum(np.abs(charge), np.abs(charge.T)))
    agreement = np.maximum(2e-18, 0.02 * np.abs(energy))
    return (np.max(np.abs(charge - charge.T) / reciprocity),
            np.max(np.abs(charge - energy) / agreement))


def test_grounded_pilot_checks_enclosing_charge_against_field_energy(pilot_root: Path):
    # Use native CSVs and core checkpoints so this check runs even without
    # the Palace plugin. For A/B, A/subs and B/subs, compare field energy
    # then both charge directions in aF, with the first conductor's charge first.
    expected = {
        'p3-mesh-coarse': ((7827.652657, 7814.444102, 7810.671481),
                           (1959.933499, 1963.000577, 1959.789010),
                           (871.851214, 875.504736, 872.275837)),
        'p3-mesh-medium': ((7807.818083, 7810.663376, 7813.302232),
                           (1958.346860, 1961.650770, 1958.456693),
                           (871.345042, 873.829902, 871.674861)),
        'p3-size-1p25': ((7808.066351, 7822.819443, 7826.343617),
                         (1958.034824, 1962.647884, 1958.035194),
                         (871.237280, 875.948187, 871.634309)),
    }
    pilot = read_message(ROOT / 'pilot-patterns.pb.json', PatternSetSpecification())
    pattern, = pilot.patterns
    for (stage, pairs), previous in zip(expected.items(), ('coarse', 'medium', 'fine'), strict=True):
        run = pilot_root / 'collected' / stage / 'runs'
        assert read_message(run / 'preparation/patterns.json', PatternSetSpecification()) == pilot
        case = run / 'cases' / pattern.id
        checkpoint = read_message(case / 'checkpoint.pb.json', CalibrationRunCheckpoint())
        assert checkpoint.case_id == pattern.id
        assert checkpoint.execution.status == SolverExecution.SUCCEEDED
        verify_artifacts(run, [checkpoint.log, *(item.artifact for item in checkpoint.outputs)])

        # In this archive the substrate, A and B have terminal IDs 1, 2 and 3.
        # Only the first three flux surfaces enclose them. The last three
        # measure directly on the conductors and fail the energy comparison.
        with (case / 'inputs/mesh.msh').open(encoding='utf-8') as mesh:
            names = {line.strip() for line in takewhile(lambda row: row.strip() != '$EndPhysicalNames', mesh)}
        assert {'2 1 "subs"', '2 2 "A"', '2 3 "B"', '2 4 "outer_boundary"'} <= names
        post = case / 'postpro'
        config = json.loads((post / 'config_resolved.json').read_text(encoding='utf-8'))
        assert config['Solver']['Order'] == 3
        boundaries = config['Boundaries']
        assert boundaries['Ground']['Attributes'] == [4]
        assert [(t['Index'], t['Attributes']) for t in boundaries['Terminal']] == [(1, [1]), (2, [2]), (3, [3])]
        surfaces = boundaries['Postprocessing']['SurfaceFlux']
        assert [(s['Index'], s['Attributes']) for s in surfaces] == [
            (1, [7]), (2, [5]), (3, [6]), (8, [1]), (9, [2]), (10, [3]),
        ]

        earlier = ROOT / f'evidence/fixed-stack-comparison/palace-{previous}/cases' / pattern.id / 'postpro'
        for name in NATIVE_CSV:
            assert (post / name).read_bytes() == (earlier / name).read_bytes()
        energy, charge, direct = _pilot_matrices(post)
        # A grounded outer boundary takes charge, so row sums need not vanish.
        assert np.all(energy.sum(axis=1) > 0)
        assert max(_charge_errors(energy, charge)) <= 1
        assert min(_charge_errors(energy, direct)) > 1
        for (i, j), values in zip(((1, 2), (1, 0), (2, 0)), pairs, strict=True):
            # Six decimal places in aF give < 1e-9 relative rounding error here.
            assert (-energy[i, j], -charge[i, j], -charge[j, i]) == approx(
                tuple(value * 1e-18 for value in values), rel=1e-9)


def _replay_grounded_pilot(root: Path, series: str = '', *, evidence: Path = PILOT
                           ) -> CalibrationQualificationReport:
    if not any(plugin.name == 'palace' for plugin in CalibrationBackendRegistry().plugins):
        pytest.skip('Palace calibration backend is not registered')
    prefix = f'{series}-' if series else ''
    study = root / f'{prefix}study.pb.json'
    copyfile(evidence / study.name, study)
    _, replay = read_verified_qualification(study, evidence / f'{prefix}qualification.pb.json')
    assert replay.report.study.tolerance.absolute_floor_f == approx(2e-18)
    assert replay.report.study.tolerance.relative_tolerance == approx(0.02)
    return replay.report


def _check_mesh_steps(case: CalibrationQualificationCaseResult, sizes: Tuple[float, ...],
                      fractions: Tuple[str, ...]) -> CalibrationRefinementResult:
    mesh, = [item for item in case.refinements if item.axis == CalibrationRefinementAxis.INITIAL_MESH_SIZE]
    assert tuple(level.parameter_value for level in mesh.levels) == approx(sizes)
    assert [step.within_budget for step in mesh.changes] == [True, True]
    largest = [max(abs(item.signed_delta_f) / item.allowed_change_f for item in step.entries)
               for step in mesh.changes]
    assert tuple(f'{ratio:.3f}' for ratio in largest) == fractions
    return mesh


def test_grounded_pilot_rejects_order_two_despite_small_mesh_changes(pilot_root: Path):
    case, = _replay_grounded_pilot(pilot_root, 'order-two').cases
    assert len(case.refinements) == 1
    mesh = _check_mesh_steps(case, (0.60, 0.45, 0.30), ('0.247', '0.393'))
    assert case.status == mesh.status == CalibrationQualificationStatus.REJECTED
    # Only the middle mesh passes reciprocity. All three miss the energy check.
    expected = [('1.340', '1.406'), ('0.960', '1.040'), ('1.293', '1.346')]
    for level, errors in zip(mesh.levels, expected, strict=True):
        post = pilot_root / 'collected' / level.collection_id / 'runs/cases' / case.case_id / 'postpro'
        assert json.loads((post / 'config_resolved.json').read_text(encoding='utf-8'))['Solver']['Order'] == 2
        energy, charge, _ = _pilot_matrices(post)
        assert tuple(f'{value:.3f}' for value in _charge_errors(energy, charge)) == errors


def test_grounded_pilot_separates_physical_margin_from_exterior_padding(pilot_root: Path):
    case, = _replay_grounded_pilot(pilot_root, 'order-three').cases
    assert case.status == CalibrationQualificationStatus.INCOMPLETE
    axes = {series.axis: series for series in case.refinements}
    assert axes[CalibrationRefinementAxis.INITIAL_MESH_SIZE].status == CalibrationQualificationStatus.STABILIZED
    assert axes[CalibrationRefinementAxis.LINEAR_SOLVER_TOLERANCE].status == CalibrationQualificationStatus.STABILIZED
    padding = axes[CalibrationRefinementAxis.EXTERIOR_PADDING]
    margin = axes[CalibrationRefinementAxis.DOMAIN_MARGIN]
    assert padding.status == CalibrationQualificationStatus.STABILIZED
    assert margin.status == CalibrationQualificationStatus.INCOMPLETE
    assert [level.parameter_value for level in padding.levels] == [4, 8, 12, 16]
    assert [level.parameter_value for level in margin.levels] == [80000, 120000, 160000]

    # The first padding change and both physical margin changes fail only
    # on the upper plate to substrate pair, in both charge and energy.
    failures = {(derivation, first, second) for derivation in (FIELD_ENERGY, SURFACE_CHARGE)
                for first, second in (('B', 'subs'), ('subs', 'B'))}
    for series, expected in ((padding, [failures, set(), set()]), (margin, [failures, failures])):
        for step, over_budget in zip(series.changes, expected, strict=True):
            actual = {(item.entry.derivation, item.entry.charge_conductor_id, item.entry.excitation_conductor_id)
                      for item in step.entries if abs(item.signed_delta_f) > item.allowed_change_f}
            assert actual == over_budget
            assert step.within_budget == (not over_budget)


def test_grounded_pilot_checks_larger_margins_on_the_coarse_mesh(pilot_root: Path):
    # The finer mesh and solver series use the smaller window, so they
    # cannot qualify the 28 µm reference even when its margin axis passes.
    case, = _replay_grounded_pilot(pilot_root, 'larger-margin').cases
    assert case.status == CalibrationQualificationStatus.INCOMPLETE
    margin, = case.refinements
    assert margin.axis == CalibrationRefinementAxis.DOMAIN_MARGIN
    assert margin.status == CalibrationQualificationStatus.STABILIZED
    assert [level.parameter_value for level in margin.levels] == [160000, 200000, 240000, 280000]
    assert [step.within_budget for step in margin.changes] == [False, True, True]


def test_grounded_pilot_28um_checks_upper_plate_charge(pilot_root: Path):
    # Check the native CSVs at the published precision, including the rejected
    # 0.90 µm mesh. The largest reciprocity defect relative to its allowance
    # is between the upper plate and substrate on all four meshes.
    expected = {
        'plate_6x8--mesh-coarse': ('7898.126', '926.658', '950.273', '926.673', '1.242', '1.274'),
        'plate_6x8--mesh-medium': ('7876.472', '925.433', '941.389', '925.415', '0.848', '0.862'),
        'midpoint-28': ('7852.181', '925.582', '934.162', '925.605', '0.458', '0.464'),
        'coarse-28': ('7829.611', '924.365', '927.056', '924.419', '0.142', '0.272'),
    }
    for stage, row in expected.items():
        run = pilot_root / 'collected' / stage / 'runs'
        patterns = read_message(run / 'preparation/patterns.json', PatternSetSpecification())
        assert patterns.domain_margin_um == '28'
        plate, = patterns.patterns
        energy, charge, _ = _pilot_matrices(run / 'cases' / plate.id / 'postpro')
        couplings = (energy[1, 2], energy[2, 0], charge[2, 0], charge[0, 2])
        values = tuple(-value * 1e18 for value in couplings) + _charge_errors(energy, charge)
        assert tuple(f'{value:.3f}' for value in values) == row


def test_grounded_pilot_28um_surface_placement(pilot_root: Path):
    # Moving the enclosing surfaces changes the mesh. The nominal result
    # alone misses the reciprocity defect at the nearer placement.
    expected = {
        'plate_6x8--surface-nearer': ('7856.302', '7896.765', '7890.575', '25.029'),
        'coarse-28': ('7829.611', '7817.394', '7824.870', '2.636'),
        'plate_6x8--surface-farther': ('7818.449', '7810.730', '7808.344', '2.873'),
    }
    for stage, row in expected.items():
        post = pilot_root / 'collected' / stage / 'runs/cases/plate_6x8/postpro'
        energy, charge, _ = _pilot_matrices(post)
        values = -energy[1, 2], -charge[1, 2], -charge[2, 1], abs(charge[2, 0] - charge[0, 2])
        assert tuple(f'{value * 1e18:.3f}' for value in values) == row
        assert all((error > 1) == (stage == 'plate_6x8--surface-nearer')
                   for error in _charge_errors(energy, charge))


def test_grounded_pilot_28um_checks_training_extremes(pilot_root: Path):
    # Both substrate pairs just miss the limit for the smallest plate
    # at 0.75 µm. Checking only the pilot or only the endpoint masks this.
    expected = {
        'plate_2x4--mesh-medium': ('1499.414', '1.010', '1.041'),
        'plate_2x4--reference': ('1484.325', '0.077', '0.313'),
        'plate_6x12--mesh-medium': ('11655.859', '0.554', '0.570'),
        'plate_6x12--reference': ('11593.273', '0.064', '0.258'),
    }
    for stage, row in expected.items():
        run = pilot_root / 'collected' / stage / 'runs'
        patterns = read_message(run / 'preparation/patterns.json', PatternSetSpecification())
        plate, = patterns.patterns
        assert patterns.domain_margin_um == '28'
        assert plate.id == stage.split('--')[0] and plate.role == TRAINING
        energy, charge, _ = _pilot_matrices(run / 'cases' / plate.id / 'postpro')
        values = -energy[1, 2] * 1e18, *_charge_errors(energy, charge)
        assert tuple(f'{value:.3f}' for value in values) == row
        for conductor in (1, 2):
            first, second = charge[0, conductor], charge[conductor, 0]
            allowance = max(2e-18, 0.02 * max(abs(first), abs(second)))
            assert (abs(first - second) > allowance) == (stage == 'plate_2x4--mesh-medium')


def test_grounded_pilot_28um_keeps_rejected_mesh_separate_from_retry(pilot_root: Path):
    initial, = _replay_grounded_pilot(pilot_root, 'initial', evidence=PILOT_28UM).cases
    retry, = _replay_grounded_pilot(pilot_root, evidence=PILOT_28UM).cases
    # The original 0.75 → 0.60 µm step passed even without the midpoint.
    # It was the coarse matrix itself that failed the physical checks.
    first = _check_mesh_steps(initial, (0.90, 0.75, 0.60), ('0.479', '0.773'))
    assert initial.status == first.status == CalibrationQualificationStatus.REJECTED
    second = _check_mesh_steps(retry, (0.75, 0.675, 0.60), ('0.424', '0.383'))
    assert second.status == CalibrationQualificationStatus.STABILIZED
    _check_stabilized_axes(retry, 'coarse-28')
    assert first.levels[1] == second.levels[0]
    assert first.levels[-1] == second.levels[-1]


def _check_stabilized_axes(case: CalibrationQualificationCaseResult, reference: str):
    # All axes must end at one native solve. Only the original pilot includes
    # the failed 16 to 20 µm margin step before the two passing steps.
    assert case.status == CalibrationQualificationStatus.STABILIZED
    axes = {axis.axis: axis for axis in case.refinements}
    assert set(axes) == {CalibrationRefinementAxis.INITIAL_MESH_SIZE, CalibrationRefinementAxis.DOMAIN_MARGIN,
                         CalibrationRefinementAxis.EXTERIOR_PADDING, CalibrationRefinementAxis.LINEAR_SOLVER_TOLERANCE}
    assert {axis.levels[-1].collection_id for axis in axes.values()} == {reference}
    assert all(axis.status == CalibrationQualificationStatus.STABILIZED for axis in axes.values())
    margin = axes[CalibrationRefinementAxis.DOMAIN_MARGIN]
    pilot = case.case_id == 'plate_6x8'
    assert [level.parameter_value for level in margin.levels] == ([160000] if pilot else []) + [200000, 240000, 280000]
    assert [step.within_budget for step in margin.changes] == ([False] if pilot else []) + [True, True]
    linear = axes[CalibrationRefinementAxis.LINEAR_SOLVER_TOLERANCE]
    padding = axes[CalibrationRefinementAxis.EXTERIOR_PADDING]
    assert [level.parameter_value for level in linear.levels] == [1e-6, 1e-8, 1e-10]
    assert [level.parameter_value for level in padding.levels] == [4, 8, 12, 16]
    assert all(step.within_budget for axis in (linear, padding) for step in axis.changes)
    assert all(len(change.entries) == 16 for axis in axes.values() for change in axis.changes)


def test_common_mesh_evidence_inventory():
    # The qualification reports do not cover the separate native resource receipts.
    receipts = list((COMMON_MESH / 'resources').glob('*.resources.txt'))
    assert len(receipts) == 20
    files = sorted(COMMON_MESH.glob('*.pb.json')) + sorted(COMMON_MESH.glob('*.tar.xz')) + sorted(receipts)
    assert (COMMON_MESH / 'SHA256SUMS').read_text(encoding='utf-8').splitlines() == [
        f'{sha256_file(path)}  {path.relative_to(COMMON_MESH).as_posix()}' for path in files]


def test_common_mesh_isolated_clearance_response(pilot_root: Path):
    # The change of a linear least-squares fit can be computed without
    # assuming absolute values for the five unmeasured reference plates.
    energies = []
    for stage in ('coarse-28', 'plate_6x8--surface-farther'):
        post = pilot_root / 'collected' / stage / 'runs/cases/plate_6x8/postpro'
        energy, charge, _ = _pilot_matrices(post)
        assert max(_charge_errors(energy, charge)) <= 1
        energies.append(-energy[1, 2] * 1e18)
    # Only the geometry and roles enter the response. The example tests
    # check that the built-in workflow and Palace use the same patterns.
    workflow = read_message(ROOT / 'workflow-fastercap.pb.json', CalibrationWorkflowSpecification())
    patterns = workflow.patterns.patterns
    features = []
    for pattern in patterns:
        width, length = float(pattern.width_um), float(pattern.length_um)
        features.append([width * length, 2 * (width + length), 1])
    design = np.array(features)
    training = np.array([p.role == TRAINING for p in patterns])
    changes = np.array([energies[1] - energies[0] if p.id == 'plate_6x8' else 0 for p in patterns])
    response, _, rank, _ = np.linalg.lstsq(design[training], changes[training], rcond=None)
    assert rank == 3
    assert f'{response[0]:.6f}' == '-0.132302'
    residuals = design @ response - changes
    pilot = next(i for i, pattern in enumerate(patterns) if pattern.id == 'plate_6x8')
    assert residuals[pilot] == max(abs(residuals[training]))
    assert f'{residuals[pilot]:.6f}' == '8.351044'
    assert {p.id: f'{delta:.6f}' for p, delta in zip(patterns, residuals, strict=True) if p.role == VALIDATION} == {
        'plate_3x9': '-0.934130', 'plate_5x6': '-1.782064'}


@pytest.fixture(scope='module')
def common_mesh_root(pilot_root: Path) -> Path:
    # Only these two qualification replays need the additional archive.
    _unpack_collections(COMMON_MESH, pilot_root)
    return pilot_root


def test_common_mesh_small_plate_finer_check(common_mesh_root: Path):
    # The 0.75 µm level failed both substrate reciprocity checks. The new
    # series includes a finer solve so the 0.60 µm result is tested on both sides.
    case, = _replay_grounded_pilot(common_mesh_root, 'small', evidence=COMMON_MESH).cases
    assert case.case_id == 'plate_2x4'
    assert case.status == CalibrationQualificationStatus.INCOMPLETE
    mesh = _check_mesh_steps(case, (0.675, 0.60, 0.525), ('0.185', '0.152'))
    assert mesh.status == CalibrationQualificationStatus.STABILIZED
    assert [level.collection_id for level in mesh.levels] == [
        'plate_2x4--edge-675', 'plate_2x4--reference', 'plate_2x4--edge-525']
    assert all(len(change.entries) == 16 for change in mesh.changes)


def test_common_mesh_checks_full_interval(common_mesh_root: Path):
    # A midpoint could split an excessive change into two passing steps.
    # Check the net change of each directed entry against the final allowance.
    report = _replay_grounded_pilot(common_mesh_root, 'common', evidence=COMMON_MESH)
    expected = {
        'plate_2x4': (('0.277', '0.114'), '0.184', ('1484.840', '1485.256', '1484.325')),
        'plate_6x8': (('0.139', '0.333'), '0.383', ('7852.181', '7843.262', '7829.611')),
        'plate_6x12': (('0.308', '0.317'), '0.624', ('11630.066', '11613.319', '11593.273')),
    }
    assert {case.case_id for case in report.cases} == set(expected)
    assert len(report.study.collections) == 31
    for case in report.cases:
        reference = 'coarse-28' if case.case_id == 'plate_6x8' else f'{case.case_id}--reference'
        _check_stabilized_axes(case, reference)
        fractions, interval, energy_af = expected[case.case_id]
        mesh = _check_mesh_steps(case, (0.675, 0.6375, 0.60), fractions)
        assert mesh.status == CalibrationQualificationStatus.STABILIZED
        first, second = mesh.changes
        assert len(first.entries) == len(second.entries) == 16
        changes = []
        for left, right in zip(first.entries, second.entries, strict=True):
            assert left.entry == right.entry
            assert left.allowed_change_f == right.allowed_change_f
            changes.append(abs(left.signed_delta_f + right.signed_delta_f) / right.allowed_change_f)
        assert max(changes) <= 1
        assert f'{max(changes):.3f}' == interval
        for level, value in zip(mesh.levels, energy_af, strict=True):
            post = common_mesh_root / 'collected' / level.collection_id / 'runs/cases' / case.case_id / 'postpro'
            energy, charge, _ = _pilot_matrices(post)
            assert f'{-energy[1, 2] * 1e18:.3f}' == value
            assert max(_charge_errors(energy, charge)) <= 1


def test_eight_rectangle_evidence_matches_published_fit():
    # Native postprocessing and typed metadata need the plugin, but never its
    # native executable. This also runs in the Palace plugin CI job.
    pytest.importorskip('klayout_pex_plugins.palace.options')

    root = ROOT / 'evidence/palace-eight-rectangles'
    for line in (root / 'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        digest, relative = line.split('  ', 1)
        assert sha256_file(root / relative) == digest, relative
    workflow = read_message(root / 'workflow.pb.json', CalibrationWorkflowSpecification())
    study = read_message(root / 'study.pb.json', CalibrationQualificationStudy())
    qualification = read_message(root / 'qualification.pb.json', CalibrationQualificationReport())
    report = read_message(root / 'fit-overlap.pb.json', CalibrationOverlapFitReport())
    assert qualification.study == study
    assert qualification.study_sha256 == report.study_sha256 == sha256_file(root / 'study.pb.json')
    assert report.qualification_sha256 == sha256_file(root / 'qualification.pb.json')
    assert study.tolerance.absolute_floor_f == approx(2e-18)
    assert study.tolerance.relative_tolerance == approx(0.02)
    assert report.residual_budget_f == approx(1e-17)
    assert report.fit.status == report.fit.ACCEPTED
    assert len(study.collections) == 64
    assert len(qualification.cases) == 8
    assert all(case.status == CalibrationQualificationStatus.STABILIZED for case in qualification.cases)
    assert len(report.fit.training_samples) == 6
    assert {sample.case_id for sample in report.fit.validation_samples} == {'plate_3x9', 'plate_5x6'}

    patterns = {pattern.id: pattern for pattern in workflow.patterns.patterns}
    native = PalaceRectangleEvidence.read(root, workflow, pair=('A', 'B'), reference_conductor='subs')
    couplings = native.couplings

    def displayed(value: float) -> str:
        # Compare recomputed fits at the six-decimal aF precision published in
        # the report. Least-squares last bits can differ between BLAS builds.
        return f'{value / 1e-18:.6f}'

    reference = native.fit('reference')
    assert displayed(reference.area_coupling_f_per_um2) == displayed(report.fit.area_coupling_f_per_um2)
    assert displayed(reference.perimeter_coupling_f_per_um) == displayed(report.fit.edge_coupling_f_per_um)
    assert displayed(reference.constant_offset_f) == displayed(report.fit.constant_offset_f)
    for sample in (*report.fit.training_samples, *report.fit.validation_samples):
        assert couplings[sample.case_id, 'reference', 'energy'] == approx(sample.solver_coupling_ab_f)
        assert displayed(reference.predictions_f[sample.case_id]) == displayed(sample.predicted_coupling_f)
    assert [displayed(sample.residual_f) for sample in report.fit.validation_samples] == ['-0.517873', '0.095719']

    # Refit every reported numerical setting from its native energy matrix.
    # Domain evidence uses grid units; the fit report expresses the setting in um.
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
            assert displayed(fit.area_coupling_f_per_um2) == displayed(level.area_coupling_f_per_um2)
            residuals = {p.id: fit.predictions_f[p.id] - couplings[p.id, stage, 'energy'] for p in patterns.values()}
            assert displayed(max(abs(residuals[p.id]) for p in patterns.values() if p.role == TRAINING)) == displayed(
                level.max_abs_training_residual_f)
            for sample in level.validation_samples:
                assert displayed(residuals[sample.case_id]) == displayed(sample.residual_f)
                sensitivity_errors.append(abs(sample.residual_f))
    assert displayed(max(sensitivity_errors)) == '1.600957'

    # Surface placement and directed charge fits are diagnostics, distinct from
    # the formal numerical-refinement acceptance result above.
    diagnostic_errors = []
    for stage in ('reference', 'surface-nearer', 'surface-farther'):
        for measurement in ('energy', 'charge-ab', 'charge-ba'):
            fit = native.fit(stage, measurement)
            diagnostic_errors.extend(abs(fit.predictions_f[p.id] - couplings[p.id, stage, measurement])
                                     for p in patterns.values() if p.role == VALIDATION)
    assert displayed(max(diagnostic_errors)) == '3.469785'
