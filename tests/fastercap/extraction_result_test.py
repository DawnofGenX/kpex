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

"""The saved result of FasterCap extraction: what the writer records, and what extraction saves and lists."""

import io
import os
from pathlib import Path
import sys
from typing import Any, List
from unittest import mock

import allure
import pytest

from kpex.common.artifacts import ArtifactError, ProtobufEncoding, read_message, sha256_file
from kpex.common.pex_result import read_pex_result
from kpex.fastercap.fastercap_error import FasterCapError, FasterCapExecutionError
from kpex.fastercap.fastercap_runner import FasterCapRunResult
from kpex.fastercap.extraction_result import fastercap_extraction_result, fastercap_solver_identity
from kpex.fastercap.pex25d_exporter import FasterCapDeck
from kpex_protobuf.kpex.result.capacitance_matrix_pb2 import CapacitanceDerivation as Derivation
from kpex_protobuf.kpex.result.pex_result_pb2 import PEXResult
from kpex_protobuf.kpex.result.solver_execution_pb2 import SolverArtifactRole, SolverExecution
from tests.common.numeric_assertions import approx
from tests.common.saved_fastercap_result import (
    CELL_NAME, FASTERCAP_VERSION, fastercap_extraction_args, save_fastercap_result, write_fastercap_deck,
    write_fastercap_outputs,
)

pytestmark = allure.parent_suite('Unit Tests')

ROWS = [[3.0e-9, -1.2345678901234567e-9], [-1.25e-9, 2.5e-9]]


def test_writer_records_native_matrix_and_relative_provenance(tmp_path: Path):
    from kpex.version import __version__
    saved = save_fastercap_result(tmp_path / 'run', ROWS)
    result = read_message(saved.path, PEXResult(), encoding=saved.encoding)
    assert (result.schema_version, result.kpex_version) == (1, __version__)
    assert result.top_cell_extraction_result.cell_name == CELL_NAME
    capacitance = result.top_cell_extraction_result.c_result.field_solver_result
    root = saved.path.parent
    assert capacitance.scene.path == 'FasterCap_Input_Files/FasterCap_Input.pex25d.scene.pb'
    assert [item.path for item in capacitance.inputs] == [path.relative_to(root).as_posix() for path in saved.inputs]
    assert [item.sha256 for item in capacitance.inputs] == [sha256_file(path) for path in saved.inputs]
    assert capacitance.log.path == saved.log.name
    output, = capacitance.outputs
    assert (output.artifact.path, output.role) == (saved.report.name, SolverArtifactRole.NUMERICAL_REPORT)
    assert list(capacitance.source_artifacts) == [capacitance.log, output.artifact]
    assert capacitance.derivation == Derivation.SURFACE_CHARGE
    execution = capacitance.execution
    assert execution.status == SolverExecution.SUCCEEDED and execution.return_code == 0
    assert list(execution.arguments) == ['FasterCap', str(saved.inputs[0])]
    assert dict(execution.controlled_environment) == {'OMP_NUM_THREADS': '1'}
    executable = Path(sys.executable).resolve()
    assert (capacitance.solver.name, capacitance.solver.version) == ('fastercap', FASTERCAP_VERSION)
    assert capacitance.solver.executable_path == str(executable)
    assert capacitance.solver.executable_sha256 == sha256_file(executable)
    assert list(capacitance.native_matrix.native_labels) == ['g1_A', 'g2_B']


def test_file_outside_the_result_directory_is_rejected(tmp_path: Path):
    from kpex.common.solver_runner import SolverInputs
    # A path that the result can't reference relatively would not survive moving the directory
    saved = save_fastercap_result(tmp_path / 'run', ROWS)
    result = read_message(saved.path, PEXResult(), encoding=saved.encoding).top_cell_extraction_result.c_result.field_solver_result
    with pytest.raises(ArtifactError, match='is not below'):
        fastercap_extraction_result(
            cell_name=CELL_NAME, scene=result.scene, inputs=SolverInputs(saved.path.parent, result.solver, result.inputs),
            log=tmp_path / 'other' / 'solver.log', report=saved.report, run=FasterCapRunResult(('FasterCap',), 0, 0.1),
            controlled_environment={}, native_matrix=result.native_matrix)


def test_undetected_version_is_recorded_as_unknown():
    _, solver = fastercap_solver_identity(sys.executable, None)
    assert solver.version == ''


def test_missing_executable_is_reported(tmp_path: Path):
    with pytest.raises(FasterCapError, match='was not found'):
        fastercap_solver_identity(str(tmp_path / 'absent'), None)


@pytest.mark.parametrize('change', ['none', 'before', 'path', 'panel-before', 'panel', 'executable', 'scene', 'launch'])
def test_layout_binds_solver_and_deck_at_launch(tmp_path: Path, change: str):
    from packaging.version import Version
    from kpex.kpex_cli import KpexCLI
    from kpex.tool_version_constraints import Tool

    files = write_fastercap_deck(tmp_path / 'deck with spaces')
    deck = files.deck(['A'])
    program = tmp_path / 'solver.exe'
    program.write_bytes(b'original')
    program.chmod(0o755)
    digest = sha256_file(program)
    args = fastercap_extraction_args(tmp_path)
    args.fastercap_exe_path = program.name
    cli = KpexCLI()
    cli.run_result = mock.Mock()
    path = tmp_path / f'{CELL_NAME}_FasterCap_Result.pb'
    path.write_bytes(b'stale result')
    log = tmp_path / f'{CELL_NAME}_FasterCap_Output.txt'
    log.write_text('old log', encoding='utf-8')

    def detect(executable: str) -> Version:
        # The report decision must describe the same program as the launch.
        if change == 'before':
            program.write_bytes(b'replacement')
        if change == 'panel-before':
            files.inputs[1].write_bytes(b'replacement')
        if change == 'path':
            # Even an identical binary at a different location is a different command target.
            other = tmp_path / 'other'
            other.mkdir()
            replacement = other / program.name
            replacement.write_bytes(program.read_bytes())
            replacement.chmod(0o755)
            os.environ['PATH'] = str(other) + os.pathsep + os.environ['PATH']
        return Version('6.2.1')

    def launch(arguments: List[str], **kwargs: Any) -> Any:
        if change == 'launch':
            raise OSError('cannot start fixture')
        if change == 'scene':
            files.scene.write_bytes(b'replacement')
        if change == 'panel':
            files.inputs[1].write_bytes(b'replacement')
        if change == 'executable':
            program.write_bytes(b'replacement')
        return mock.Mock(returncode=0, stdout=io.StringIO(
            'Capacitance matrix is:\nDimension 1 x 1\ng1_A 2e-9\n'))

    with mock.patch.dict(os.environ, {'PATH': str(tmp_path) + os.pathsep + os.environ['PATH']}), \
         mock.patch.object(Tool, 'detect_version', side_effect=detect), \
         mock.patch('kpex.common.solver_runner.subprocess.Popen', side_effect=launch) as start, \
         mock.patch('kpex.common.capacitance_matrix.symmetrized_capacitance_matrix', side_effect=MatrixObserved):
        expected = {'none': MatrixObserved, 'scene': ArtifactError}.get(change, FasterCapExecutionError)
        with pytest.raises(expected) as caught:
            cli.run_fastercap_extraction(args, mock.Mock(), deck, str(files.scene), None, mock.Mock())

    before_launch = change in ('before', 'path', 'panel-before')
    assert start.call_count == (0 if before_launch else 1)
    if before_launch:
        assert log.read_text(encoding='utf-8') == 'old log'
    if change != 'none':
        assert not path.exists()
        if change == 'scene':
            assert files.scene.name in str(caught.value)
        else:
            assert caught.value.result.returncode == (None if before_launch or change == 'launch' else 0)
        if change in ('panel', 'executable', 'scene'):
            assert 'g1_A' in log.read_text(encoding='utf-8')
        return
    assert 'old log' not in log.read_text(encoding='utf-8')
    assert start.call_args.kwargs['executable'] == str(program.resolve())
    saved = read_pex_result(path).top_cell_extraction_result.c_result.field_solver_result
    assert (saved.solver.executable_path, saved.solver.executable_sha256) == (str(program.resolve()), digest)
    assert list(saved.execution.arguments) == start.call_args.args[0] == [
        program.name, '-b', '-i', '-v', '-a0.05', '-d0.5', '-f0', '-ap', f'"{deck.list_file}"']
    assert [item.sha256 for item in saved.inputs] == [sha256_file(item) for item in files.inputs]


class MatrixObserved(Exception):
    """Stops extraction at the existing netlist-processing boundary"""


@pytest.mark.skipif(os.name != 'posix', reason='POSIX script dispatch by invocation name')
@pytest.mark.parametrize('lookup', ['explicit', 'PATH'])
def test_layout_probes_and_runs_same_wrapper_alias(tmp_path: Path, lookup: str):
    from kpex.kpex_cli import KpexCLI

    files = write_fastercap_deck(tmp_path / 'deck')
    program = tmp_path / 'dispatch'
    alias = tmp_path / 'FasterCap'
    # The kernel supplies the script path as $0. Preserving argv alone can select
    # a different program at launch even when both names have identical bytes.
    program.write_text(
        '#!/bin/sh\n'
        'case "$0" in\n'
        '  */FasterCap) version=6.2.1; value=2e-9 ;;\n'
        '  *) version=6.4.0; value=4e-9 ;;\n'
        'esac\n'
        'echo "FasterCap $version"\n'
        'if [ "$1" != "--version" ]; then\n'
        '  echo "Capacitance matrix is:"\n'
        '  echo "Dimension 1 x 1"\n'
        '  echo "g1_A $value"\n'
        'fi\n', encoding='utf-8')
    program.chmod(0o755)
    alias.symlink_to(program)
    args = fastercap_extraction_args(tmp_path)
    args.fastercap_exe_path = alias.name if lookup == 'PATH' else str(alias)
    cli = KpexCLI()
    cli.run_result = mock.Mock()
    with mock.patch.dict(os.environ, {'PATH': str(tmp_path) + os.pathsep + os.environ['PATH']}), \
         mock.patch('kpex.common.capacitance_matrix.symmetrized_capacitance_matrix', side_effect=MatrixObserved), \
         pytest.raises(MatrixObserved):
        cli.run_fastercap_extraction(args, mock.Mock(), files.deck(['A']), str(files.scene), None, mock.Mock())

    result = read_pex_result(tmp_path / f'{CELL_NAME}_FasterCap_Result.pb')
    field = result.top_cell_extraction_result.c_result.field_solver_result
    assert field.execution.arguments[0] == args.fastercap_exe_path
    assert field.solver.executable_path == str(program.resolve())
    assert field.solver.executable_sha256 == sha256_file(program)
    assert field.solver.version == '6.2.1'
    assert field.native_matrix.rows[0].values[0] == approx(2e-15)


@pytest.mark.parametrize('link', ['hardlink', 'symlink', 'same-name'])
def test_layout_log_link_cannot_truncate_panel(tmp_path: Path, link: str):
    from kpex.kpex_cli import KpexCLI
    from kpex.tool_version_constraints import Tool

    files = write_fastercap_deck(tmp_path / 'deck')
    panel = files.inputs[1]
    original = panel.read_bytes()
    log = tmp_path / f'{CELL_NAME}_FasterCap_Output.txt'
    if link == 'same-name':
        # A deck can already use the requested log name as a panel file.
        panel.rename(log)
        panel = files.inputs[1] = log
        files.inputs[0].write_text(f'C {panel} 1.0 0 0 0\n', encoding='utf-8')
    elif link == 'hardlink':
        log.hardlink_to(panel)
    else:
        try:
            log.symlink_to(panel)
        except OSError as exc:
            pytest.skip(f'Cannot create a symlink: {exc}')

    def launch(*args: Any, **kwargs: Any):
        assert panel.read_bytes() == original
        raise AssertionError('solver launched on linked log')

    cli = KpexCLI()
    cli.run_result = mock.Mock()
    with mock.patch.dict(os.environ, {}), mock.patch.object(Tool, 'detect_version', return_value=None), \
         mock.patch('subprocess.Popen', side_effect=launch) as start, \
         pytest.raises(FasterCapExecutionError) as caught:
        cli.run_fastercap_extraction(fastercap_extraction_args(tmp_path), mock.Mock(), files.deck(['A']),
                                     str(files.scene), None, mock.Mock())
    start.assert_not_called()
    assert caught.value.result.returncode is None
    assert panel.read_bytes() == original
    assert log.samefile(panel)


@pytest.mark.skipif(os.name != 'posix', reason='POSIX executable script')
def test_layout_log_cannot_truncate_solver_itself(tmp_path: Path):
    from kpex.kpex_cli import KpexCLI

    files = write_fastercap_deck(tmp_path / 'deck')
    # The configured executable can itself have the generated log name.
    program = tmp_path / f'{CELL_NAME}_FasterCap_Output.txt'
    original = b'#!/bin/sh\necho FasterCap 6.2.1\n'
    program.write_bytes(original)
    program.chmod(0o755)
    args = fastercap_extraction_args(tmp_path)
    args.fastercap_exe_path = str(program)
    cli = KpexCLI()
    cli.run_result = mock.Mock()
    with mock.patch.dict(os.environ, {}), pytest.raises(FasterCapExecutionError) as caught:
        cli.run_fastercap_extraction(args, mock.Mock(), files.deck(['A']), str(files.scene), None, mock.Mock())
    assert program.read_bytes() == original
    assert caught.value.result.returncode is None


def _extract(output: Path, deck: FasterCapDeck, scene: Path, version: str, labels: List[str],
             rows: List[List[float]], *, fail: bool = False,
             encoding: ProtobufEncoding = ProtobufEncoding.BINARY) -> mock.Mock:
    from packaging.version import Version
    from kpex.kpex_cli import KpexCLI
    from kpex.tool_version_constraints import Tool

    def run(**kwargs: Any) -> FasterCapRunResult:
        report = Path(kwargs['report_path']) if kwargs['report_path'] is not None else None
        write_fastercap_outputs(Path(kwargs['log_path']), report, deck.list_file, labels, rows)
        result = FasterCapRunResult(('FasterCap', deck.list_file), 75 if fail else 0, 0.1, kwargs['report_path'])
        if fail:
            raise FasterCapExecutionError('GMRES failed', result=result)
        return result

    def observe(matrix: Any):
        raise MatrixObserved

    cli = KpexCLI()
    cli.run_result = mock.Mock()
    with mock.patch.object(Tool, 'detect_version', return_value=Version(version)), \
         mock.patch('kpex.kpex_cli.run_fastercap', side_effect=run), \
         mock.patch('kpex.common.capacitance_matrix.symmetrized_capacitance_matrix', observe), \
         mock.patch.dict('os.environ', {}):
        with pytest.raises(FasterCapExecutionError if fail else MatrixObserved):
            cli.run_fastercap_extraction(fastercap_extraction_args(output, encoding), mock.Mock(), deck, str(scene),
                                         None, mock.Mock())
    return cli.run_result


@pytest.mark.parametrize('version,encoding', [('6.2.1', ProtobufEncoding.BINARY),
                                              ('6.3.0', ProtobufEncoding.BINARY),
                                              ('6.3.0', ProtobufEncoding.JSON)])
def test_extraction_saves_and_lists_result_of_its_deck(tmp_path: Path, version: str, encoding: ProtobufEncoding):
    # The deck has no conductor of the scene's buried part: the saved result must read back
    # with exactly the conductors of the deck, before the netlist derives from the matrix
    from kpex import pex25d
    from kpex.extraction_engine import ExtractionEngine
    from kpex.fastercap.pex25d_exporter import FasterCapSceneExporter
    from kpex.run_result import FileKind
    from tests.pex25d.pex25d_fixtures import buried_accounting_part_scene
    scene = buried_accounting_part_scene()
    deck = FasterCapSceneExporter().export_deck(scene, output_dir_path=str(tmp_path / 'deck'))
    scene_path = tmp_path / 'deck' / 'scene.pex25d.scene.pb'
    pex25d.write(scene, str(scene_path))
    labels = [f'g{index + 1}_{name}' for index, name in enumerate(deck.conductor_ids)]
    rows = [[3e-9 if i == j else -1e-9 - 1e-12 * i for j in range(len(labels))] for i in range(len(labels))]

    run_result = _extract(tmp_path, deck, scene_path, version, labels, rows, encoding=encoding)

    path = tmp_path / f'{CELL_NAME}_FasterCap_Result{encoding.suffix}'
    assert mock.call(FileKind.PEX_RESULT, str(path), engine=ExtractionEngine.FASTERCAP) \
        in run_result.add_file.call_args_list
    capacitance = read_pex_result(path, conductor_ids=deck.conductor_ids) \
        .top_cell_extraction_result.c_result.field_solver_result
    assert [list(row.values) for row in capacitance.native_matrix.rows] == [[v / 1e6 for v in row] for row in rows]
    assert capacitance.scene.path == 'deck/scene.pex25d.scene.pb'
    assert [item.path for item in capacitance.inputs] == \
        [Path(path).relative_to(tmp_path).as_posix() for path in deck.paths]
    assert capacitance.inputs[0].path.endswith('.lst')
    reports = [f'{CELL_NAME}_FasterCap_Report.json'] if version == '6.3.0' else []
    assert [item.path for item in capacitance.source_artifacts] == [f'{CELL_NAME}_FasterCap_Output.txt', *reports]
    assert capacitance.solver.version == version


@pytest.mark.parametrize('earlier,rerun', [(ProtobufEncoding.BINARY, ProtobufEncoding.BINARY),
                                           (ProtobufEncoding.JSON, ProtobufEncoding.BINARY),
                                           (ProtobufEncoding.BINARY, ProtobufEncoding.JSON)])
@pytest.mark.parametrize('fail', [False, True])
def test_rerun_leaves_no_result_of_the_earlier_run(tmp_path: Path, earlier: ProtobufEncoding,
                                                   rerun: ProtobufEncoding, fail: bool):
    # A result that outlived a rerun would describe outputs that the rerun replaced,
    # also if it was saved in the other encoding
    files = write_fastercap_deck(tmp_path / 'deck')
    deck = files.deck(['A', 'B'])
    _extract(tmp_path, deck, files.scene, '6.3.0', ['g1_A', 'g2_B'], ROWS, encoding=earlier)
    assert (tmp_path / f'{CELL_NAME}_FasterCap_Result{earlier.suffix}').is_file()
    _extract(tmp_path, deck, files.scene, '6.3.0', ['g1_A', 'g2_B'], ROWS, fail=fail, encoding=rerun)
    expected = [] if fail else [f'{CELL_NAME}_FasterCap_Result{rerun.suffix}']
    assert sorted(path.name for path in tmp_path.glob(f'{CELL_NAME}_FasterCap_Result.pb*')) == expected
