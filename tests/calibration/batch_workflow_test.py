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

"""Per-case scheduling and offline reuse of supervised calibration results."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from kpex.calibration import batch_workflow
from kpex.calibration.batch import BatchOperation, task_run
from kpex.calibration.qualification_evidence import read_collection, read_measurement
from kpex.calibration.validation import CalibrationError
from kpex.common.artifacts import ArtifactError, read_message, sha256_file, write_message
from kpex.pex25d.diagnostics import ExitCode
from kpex_protobuf.kpex.calibration.patterns_pb2 import TRAINING, VALIDATION
from kpex_protobuf.kpex.calibration.workflow_pb2 import CalibrationWorkflowSpecification
from tests.common.calibration_study_evidence import STUDY_ROOT
from tests.common.calibration_study import mock_solver
from tests.common.numeric_assertions import approx


EXAMPLES = Path(__file__).resolve().parents[2] / 'examples/calibration'
EXAMPLE = EXAMPLES / 'length/workflow.pb.json'
IMAGE = 'sha256:' + 'a' * 64


def test_plan_preserves_case_roles_and_independent_refinement_series():
    workflow = read_message(EXAMPLE, CalibrationWorkflowSpecification())
    # Case order drives task names. Pattern order must not select a different geometry.
    workflow.patterns.patterns.reverse()
    study, tasks = batch_workflow.plan(workflow)
    assert len(tasks) == len(study.collections) == 28
    assert {item.id: item.collection.path for item in study.collections} == {
        name: f'completed/{name}/collection/collection.pb.json' for name in tasks}
    patterns = {p.id: p for p in workflow.patterns.patterns}
    assert [patterns[c.case_id].role for c in study.cases] == [TRAINING, TRAINING, VALIDATION, TRAINING]
    for case, requested in zip(study.cases, workflow.cases, strict=True):
        assert case.case_id == requested.case_id
        for series, original in zip(case.refinements, requested.refinements, strict=True):
            assert series.axis == original.axis
            assert series.collection_ids[-1] == case.reference_collection_id
            selected = [tasks[name] for name in series.collection_ids]
            assert {task.case_id for task in selected} == {case.case_id}
            assert [task.run.id for task in selected] == list(original.collection_ids)
    for task in tasks.values():
        assert task_run(workflow, task.name) == task.run
        specification = task.patterns(workflow)
        assert list(specification.patterns) == [patterns[task.case_id]]
        assert specification.domain_margin_um == task.run.domain_margin_um
        assert specification.targets == workflow.patterns.targets


@pytest.mark.parametrize('name', ['c0000-r01', 'c0005-r01', 'c0001-r00', 'c0001-r08', 'c1-r1'])
def test_invalid_task_does_not_bind_evidence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str):
    # Invalid requests must leave no image or kernel binding for the next run.
    check = Mock()
    monkeypatch.setattr(batch_workflow, 'check_memory_limit', check)
    evidence = tmp_path / 'evidence'
    with pytest.raises(CalibrationError, match=rf'{name}.*c0001-r01.*c0004-r07'):
        batch_workflow.execute(EXAMPLE, evidence, IMAGE, tmp_path, BatchOperation.SOLVE, name)
    check.assert_not_called()
    assert not evidence.exists()


@pytest.fixture
def native(monkeypatch: pytest.MonkeyPatch) -> Mock:
    # Preserve the preparation, deck export, checkpoint and collection. Only
    # the native executable and the container's cgroup need replacements.
    matrix = Mock(return_value=[[5e-9, -2e-9, -1e-9], [-2e-9, 6e-9, -3e-9], [-1e-9, -3e-9, 7e-9]])
    mock_solver(monkeypatch, matrix, conductor_labels=('g1_B', 'g2_subs', 'g3_A'), export_geometry=True)
    monkeypatch.setattr(batch_workflow, 'check_memory_limit', Mock())
    return matrix


def test_resume_verifies_one_completed_holdout_and_its_native_output(tmp_path: Path, native: Mock,
                                                                    capsys: pytest.CaptureFixture[str]):
    evidence = tmp_path / 'evidence'
    attempt = tmp_path / 'attempt'
    attempt.mkdir()
    assert batch_workflow.execute(EXAMPLE, evidence, IMAGE, attempt, BatchOperation.PREFLIGHT, '') == 0
    pending = [line for line in capsys.readouterr().out.splitlines() if line.startswith('Pending ')]
    # The reference is declared first and used by every axis. Schedule it
    # only once per geometry and start each geometry on its coarsest mesh.
    workflow = read_message(EXAMPLE, CalibrationWorkflowSpecification())
    study, tasks = batch_workflow.plan(workflow)
    assert len(pending) == len(tasks)
    assert set(pending) == {f'Pending {task.name} {task.case_id} {task.run.id}' for task in tasks.values()}
    for case in study.cases:
        first = next(line for line in pending if line.split()[2] == case.case_id)
        assert first.endswith(' mesh-coarse')
    name, case_id = 'c0003-r04', 'met1_12um'
    native.assert_not_called()
    assert batch_workflow.execute(EXAMPLE, evidence, IMAGE, attempt, BatchOperation.SOLVE, name) == 0
    native.assert_called_once()

    # The supervisor publishes a successful attempt only after the last resource sample.
    completed = evidence / 'completed' / name
    attempt.rename(completed)
    collection = completed / 'collection/collection.pb.json'
    run = read_collection(collection, sha256_file(collection))
    measurement = read_measurement(run, case_id)
    assert measurement.pattern.role == VALIDATION
    assert measurement.evaluation.measured_matrix.rows[0].values[1] == approx(-1e-15)
    assert not (completed / 'prepared').exists() and not (completed / 'run').exists()
    assert batch_workflow.execute(EXAMPLE, evidence, IMAGE, tmp_path, BatchOperation.PREFLIGHT, '') == 0
    resumed = [line for line in capsys.readouterr().out.splitlines() if line.startswith('Pending ')]
    pending.remove(f'Pending {name} {case_id} mesh-coarse')
    assert resumed == pending
    with pytest.raises(CalibrationError, match='27 tasks still pending'):
        batch_workflow.execute(EXAMPLE, evidence, IMAGE, tmp_path, BatchOperation.ANALYZE, '')
    assert not (evidence / 'study.pb.json').exists()

    # A different physical domain can have identical case and solver options.
    # Check the preparation independently of the workflow file fingerprint.
    tasks[name].run.domain_margin_um = '6'
    with pytest.raises(CalibrationError, match=name):
        batch_workflow._verify(evidence, study, tasks, workflow)

    # The success stamp and collection are unchanged. Resume must still
    # detect damage to an artifact referenced through the collection.
    report, = [path for path in run.artifacts if path.endswith('/numerical-report.json')]
    (run.root / report).write_bytes(b'truncated')
    with pytest.raises(ArtifactError, match='SHA256 mismatch'):
        batch_workflow.execute(EXAMPLE, evidence, IMAGE, tmp_path, BatchOperation.PREFLIGHT, '')
    native.assert_called_once()


@pytest.mark.parametrize('change', ['image', 'workflow', 'snapshot'])
def test_resume_rejects_changed_inputs_before_solving(tmp_path: Path, native: Mock, change: str):
    source = tmp_path / 'workflow.pb.json'
    source.write_bytes(EXAMPLE.read_bytes())
    evidence = tmp_path / 'evidence'
    assert batch_workflow.execute(source, evidence, IMAGE, tmp_path, BatchOperation.PREFLIGHT, '') == 0
    image = IMAGE
    if change == 'image':
        image = 'sha256:' + 'b' * 64
    else:
        path = source if change == 'workflow' else evidence / 'inputs' / '0' / source.name
        workflow = read_message(path, CalibrationWorkflowSpecification())
        workflow.runs[0].options.solver_timeout_seconds += 1
        write_message(path, workflow, replace=True)
    with pytest.raises(CalibrationError, match='changed|differs'):
        batch_workflow.execute(source, evidence, image, tmp_path, BatchOperation.SOLVE, 'c0001-r04')
    native.assert_not_called()
    assert not (tmp_path / 'prepared').exists()


@pytest.mark.parametrize('failed_stage', ['qualify', 'fit-sidewall'])
def test_analysis_propagates_diagnostics_and_requires_qualification(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                   failed_stage: str):
    source = STUDY_ROOT / 'sidewall/workflow-fastercap.pb.json'
    workflow = read_message(source, CalibrationWorkflowSpecification())
    study, _ = batch_workflow.plan(workflow)
    # The analysis subprocesses are tested separately. Here the worker must
    # preserve the diagnostic exit code and pass the requested gap holdout.
    failed = Mock(returncode=ExitCode.DIAGNOSTIC_ERRORS)
    run = Mock(side_effect=[failed] if failed_stage == 'qualify' else [Mock(returncode=0), failed])
    monkeypatch.setattr(batch_workflow.subprocess, 'run', run)
    assert batch_workflow._analyze(workflow, study, tmp_path, tmp_path) == ExitCode.DIAGNOSTIC_ERRORS
    commands = [call.args[0] for call in run.call_args_list]
    assert [cmd[4] for cmd in commands] == (['qualify'] if failed_stage == 'qualify' else ['qualify', 'fit-sidewall'])
    if failed_stage == 'fit-sidewall':
        fit = commands[-1]
        assert fit[fit.index('--validation-gaps-um') + 1] == '0.56'
        assert fit[fit.index('--qualification') + 1] == tmp_path / 'qualification/qualification.pb.json'
