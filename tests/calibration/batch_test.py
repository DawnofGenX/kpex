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

"""Exercise the actual host dispatcher with a synthetic Docker command."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from typing import Dict, List, Sequence
from unittest.mock import Mock

import pytest

from kpex.calibration import batch
from kpex.calibration.batch import BatchOperation
from kpex.calibration.validation import CalibrationError
from kpex.common.artifacts import read_message, sha256_file, write_message
from kpex_protobuf.kpex.calibration.workflow_pb2 import CalibrationWorkflowSpecification

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / 'examples/calibration/length/workflow.pb.json'
HOST = pytest.mark.skipif(sys.platform not in ('darwin', 'linux'), reason='Requires Bash and Docker host tools')


def test_only_publish_after_final_sample(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    task = 'c0001-r01'
    completed = tmp_path / 'evidence' / 'completed' / task
    completed.parent.mkdir(parents=True)
    attempts: List[Path] = []

    def supervise(command: Sequence[str], output: Path, maximum_bytes: int, timeout_seconds: float) -> int:
        assert command[-2:] == ['solve', task]
        assert not completed.exists()
        output.mkdir(parents=True)
        attempts.append(output)
        (output / 'resources.txt').write_text('sample', encoding='utf-8')
        return int(len(attempts) == 1)

    monkeypatch.setattr(batch, 'run_guarded', supervise)
    args = (EXAMPLE, tmp_path, 'image', BatchOperation.SOLVE)
    with pytest.raises(CalibrationError):
        batch.dispatch(*args, '../escape')
    assert batch.dispatch(*args, task) == 1
    assert not completed.exists()
    assert batch.dispatch(*args, task) == 0
    assert (completed / 'resources.txt').is_file()
    assert (attempts[0] / 'resources.txt').is_file()
    with pytest.raises(CalibrationError, match='already completed'):
        batch.dispatch(*args, task)
    assert len(attempts) == 2


@pytest.mark.parametrize('timeout', [899.5, 900, 900.5, 1199.5, 1200, 1200.5, 1800])
def test_solve_deadline_tracks_selected_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, timeout: float):
    # Cross the former 1200 s cutoff both with and without the 300 s
    # allowance. A different first run catches use of a workflow-wide timeout.
    workflow = read_message(EXAMPLE, CalibrationWorkflowSpecification())
    workflow.runs[0].options.solver_timeout_seconds = 2400
    workflow.runs[-1].options.solver_timeout_seconds = timeout
    source = write_message(tmp_path / 'workflow.pb.json', workflow)
    guard = Mock(return_value=1)
    monkeypatch.setattr(batch, 'run_guarded', guard)
    assert batch.dispatch(source, tmp_path, 'image', BatchOperation.SOLVE, 'c0004-r07') == 1
    assert guard.call_args.kwargs == {'maximum_bytes': 5 << 30, 'timeout_seconds': timeout + 300}


@pytest.mark.parametrize('problem,diagnostic', [
    ('missing workflow', 'workflow.pb.json'), ('unknown task', 'c0004-r07'),
    ('zero timeout', 'solver_timeout_seconds'), ('unknown operation', 'preflight'),
])
def test_invalid_dispatch_exits_before_launch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                             capsys: pytest.CaptureFixture[str], problem: str, diagnostic: str):
    source = tmp_path / 'workflow.pb.json'
    if problem != 'missing workflow':
        workflow = read_message(EXAMPLE, CalibrationWorkflowSpecification())
        if problem == 'zero timeout':
            workflow.runs[0].options.solver_timeout_seconds = 0
        write_message(source, workflow)
    operation = 'invalid' if problem == 'unknown operation' else 'solve'
    task = 'c0001-r08' if problem == 'unknown task' else 'c0001-r01'
    output = tmp_path / 'output'
    monkeypatch.setattr(sys, 'argv', ['batch', str(source), str(output), 'image', operation, task])
    guard = Mock()
    monkeypatch.setattr(batch, 'run_guarded', guard)
    with pytest.raises(SystemExit) as exc:
        batch.main()
    assert exc.value.code == 2
    assert diagnostic in capsys.readouterr().err
    guard.assert_not_called()
    assert not output.exists()


@pytest.mark.parametrize('operation', [BatchOperation.PREFLIGHT, BatchOperation.ANALYZE])
def test_non_solver_deadline_and_display_of_native_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                      capsys: pytest.CaptureFixture[str], operation: BatchOperation):
    def supervise(command: Sequence[str], output: Path, maximum_bytes: int, timeout_seconds: float) -> int:
        assert timeout_seconds == 1200
        output.mkdir(parents=True)
        (output / 'worker.log').write_bytes(b'Pending c0001-r01 a b\nsolver said \xb5m\n')
        return 0

    monkeypatch.setattr(batch, 'run_guarded', supervise)
    assert batch.dispatch(EXAMPLE, tmp_path, 'image', operation, '') == 0
    assert capsys.readouterr().out == 'Pending c0001-r01 a b\nsolver said \ufffdm\n'


@pytest.fixture
def host(tmp_path: Path) -> Dict[str, str]:
    shutil.copy(ROOT / 'scripts/calibration_batch/batch', tmp_path)
    for folder in ('workflows', 'wheels'):
        (tmp_path / folder).mkdir()
    inputs = ['workflows/example.pb.json', 'wheels/example.whl', 'Dockerfile']
    for name in inputs:
        (tmp_path / name).touch()
    (tmp_path / 'SHA256SUMS').write_text(''.join(f'{sha256_file(tmp_path / name)}  {name}\n' for name in inputs),
                                         encoding='ascii')

    def command(name: str, script: str):
        path = tmp_path / name
        path.write_text('#!/bin/bash\nset -eu\n' + script, encoding='utf-8')
        path.chmod(0o755)

    command('uname', 'echo "${HOST_OS:-Linux}"')
    command('df', 'echo "/dev/sda 1 1 99999999 0% /"')
    command('awk', 'if [[ "${!#}" == /proc/mounts ]]; then echo /; else exec /usr/bin/awk "$@"; fi')
    command('docker', r"""
case "$1" in
    info) echo "linux ${ARCH:-x86_64} ${VERSION:-1} /var/lib/docker" ;;
    image) exit 1 ;;
    build) cat >/dev/null; printf 'sha256:%064d\n' 0 > "$5" ;;
    run)
        if [[ "$*" == *--entrypoint* ]]; then
            echo "MemAvailable: ${RAM:-99000000} kB"
            echo '/dev/vda 1 1 99999999 0% /'
            printf '0,0,0\n1,0,0\n2,1,0\n'
            exit
        fi
        echo "$*" >> docker.log
        case "${!#}" in
            preflight)
                echo '0/3 completed'
                echo 'Pending c0001-r02 first coarse'
                echo 'Pending c0001-r01 first reference'
                echo 'Pending c0002-r02 second coarse' ;;
            analyze) touch analyzed ;;
            c0001-r02) [[ -z "${FAIL:-}" ]] ;;
        esac ;;
    *) exit 55 ;;
esac
""")
    return dict(os.environ, PATH=str(tmp_path) + os.pathsep + os.environ['PATH'])


def _run(root: Path, env: Dict[str, str], *args: str, success: bool = True) -> str:
    result = subprocess.run(['bash', 'batch', *args], cwd=root, env=env, encoding='utf-8', capture_output=True,
                            timeout=20)
    assert (result.returncode == 0) == success, result.stdout + result.stderr
    return result.stdout + result.stderr


@HOST
@pytest.mark.parametrize('version', ['1', '2'])
def test_dispatch_pilot_parallel_lanes_and_return_archive(tmp_path: Path, host: Dict[str, str], version: str):
    host['VERSION'] = version
    _run(tmp_path, host, 'build')
    _run(tmp_path, host, 'run', '--workers', '2')
    commands = (tmp_path / 'docker.log').read_text(encoding='utf-8').splitlines()
    assert len(commands) == 5
    assert commands[0].endswith(' preflight')
    assert commands[1].endswith(' solve c0001-r02')
    assert commands[-1].endswith(' analyze')
    # Check Docker options before the image for every guarded stage, including the pilot.
    options = [line.partition(' sha256:')[0] for line in commands]
    assert all('--cgroupns=private' in flags.split() for flags in options)
    assert all('--memory 5g --memory-swap 5g' in flags for flags in options)
    assert all(('--memory-swappiness 0' in flags) == (version == '1') for flags in options)
    # Sibling hardware threads 0 and 1 belong to the same core.
    assert sorted((line.split('--cpuset-cpus ')[1][0], line.split()[-1]) for line in commands[2:4]) == [
        ('0', 'c0001-r01'), ('2', 'c0002-r02')]
    packed = _run(tmp_path, host, 'pack')
    folder, receipt = packed.splitlines()
    digest, filename = receipt.split()
    assert sha256_file(Path(folder) / filename) == digest
    with tarfile.open(Path(folder) / filename) as archive:
        assert any(path.endswith('/example.log') for path in archive.getnames())


@HOST
def test_host_stops_before_fanning_out(tmp_path: Path, host: Dict[str, str]):
    _run(tmp_path, host, 'build')
    for workers in ('0', '3', '9', '1.0'):
        _run(tmp_path, host, 'run', '--workers', workers, success=False)
    assert not (tmp_path / 'docker.log').exists()
    _run(tmp_path, dict(host, VERSION='2', FAIL='1'), 'run', '--workers', '2', success=False)
    commands = (tmp_path / 'docker.log').read_text(encoding='utf-8').splitlines()
    assert len(commands) == 2 and commands[-1].endswith(' solve c0001-r02')
    assert '--memory-swappiness' not in commands[-1]
    (tmp_path / 'workflows/stale.pb.json').touch()
    assert 'Unexpected' in _run(tmp_path, host, 'pilot', success=False)


@HOST
@pytest.mark.parametrize(('system', 'arch', 'memory_gib', 'lanes'), [
    ('Linux', 'x86_64', 120, 2), ('Linux', 'aarch64', 480, 2), ('Darwin', 'arm64', 6, 1),
])
def test_auto_size_from_docker_and_host(tmp_path: Path, host: Dict[str, str], system: str, arch: str,
                                       memory_gib: int, lanes: int):
    env = dict(host, HOST_OS=system, ARCH=arch, RAM=str(memory_gib * 1024 ** 2),
               DOCKER_DISK=str(tmp_path / 'Dockerfile'))
    _run(tmp_path, env, 'build')
    output = _run(tmp_path, env, 'run')
    assert f'worker limit {lanes}' in output
    commands = (tmp_path / 'docker.log').read_text(encoding='utf-8').splitlines()
    target = 'amd64' if arch == 'x86_64' else 'arm64'
    assert all(f'--platform linux/{target}' in line for line in commands)
    assert len({line.split('--cpuset-cpus ')[1][0] for line in commands}) == lanes

    # Below one container plus the host reserve, even the pilot must stop.
    low = dict(env, RAM=str((6 if system == 'Darwin' else 17) * 1024 ** 2 - 1))
    assert 'Insufficient' in _run(tmp_path, low, 'pilot', success=False)
    assert 'Expected Linux' in _run(tmp_path, dict(env, ARCH='unknown'), 'build', success=False)
