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

"""Verify the host handoff without building images or running a field solver."""

import hashlib
from pathlib import Path
from shutil import copyfile
import tarfile

import pytest

from scripts.calibration_batch.bundle import main
from tests.common.calibration_study_evidence import STUDY_ROOT
from tests.common.cli_runner import run_cli

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'scripts/calibration_batch'
WORKFLOW = STUDY_ROOT / 'substrate/workflow-palace.pb.json'


@pytest.fixture
def wheels(tmp_path: Path) -> Path:
    directory = tmp_path / 'wheel directory'
    directory.mkdir()
    for package in ('kpex', 'kpex_plugin_gmsh', 'kpex_plugin_palace'):
        (directory / f'{package}-1.0-py3-none-any.whl').write_bytes(package.encode('utf-8'))
    return directory


def test_portable_batch_contains_only_selected_inputs(tmp_path: Path, wheels: Path):
    # Both legal name lengths. Content and modes must survive the move to Linux.
    short = copyfile(WORKFLOW, tmp_path / 'a.pb.json')
    overlap = STUDY_ROOT / 'overlap/workflow-palace.pb.json'
    long = copyfile(overlap, tmp_path / ('B_' * 32 + '.pb.json'))
    expected = {name: SCRIPTS / name for name in ('batch', 'Dockerfile', 'README.md')}
    expected.update({f'wheels/{path.name}': path for path in wheels.iterdir()})
    expected.update({f'workflows/{path.name}': path for path in (short, long)})
    (wheels / 'other-1.0-py3-none-any.whl').write_bytes(b'other')
    first = tmp_path / 'first.tar.gz'
    second = tmp_path / 'second.tar.gz'
    for output, a, b in ((first, short, long), (second, long, short)):
        code, message = run_cli(main, [str(wheels), str(output), str(a), str(b)])
        assert code == 0, message
    assert first.read_bytes() == second.read_bytes()
    with tarfile.open(first, 'r:gz') as archive:
        assert all(item.isfile() for item in archive)
        assert sorted(archive.getnames()) == sorted(
            f'calibration-batch/{name}' for name in (*expected, 'SHA256SUMS'))
        assert archive.getmember('calibration-batch/batch').mode == 0o755
        receipts = archive.extractfile('calibration-batch/SHA256SUMS').read().decode('utf-8').splitlines()
        for name, source in expected.items():
            data = archive.extractfile(f'calibration-batch/{name}').read()
            assert data == source.read_bytes()
            assert f'{hashlib.sha256(data).hexdigest()}  {name}' in receipts
        assert len(receipts) == len(expected)


@pytest.mark.parametrize('bad_name', ['.pb.json', '_a.pb.json', 'a' * 65 + '.pb.json', 'a.json'])
def test_invalid_workflow_name_leaves_no_archive(tmp_path: Path, wheels: Path, bad_name: str):
    output = tmp_path / 'batch.tar.gz'
    invalid = copyfile(WORKFLOW, tmp_path / bad_name)
    code, message = run_cli(main, [str(wheels), str(output), str(invalid)])
    assert code == 2 and 'NAME.pb.json' in message
    assert not output.exists()


def test_ambiguous_handoff_never_replaces_an_archive(tmp_path: Path, wheels: Path):
    output = tmp_path / 'batch.tar.gz'
    command = [str(wheels), str(output), str(WORKFLOW)]
    code, message = run_cli(main, [*command, str(WORKFLOW)])
    assert code == 2 and 'Duplicate workflow' in message
    assert not output.exists()

    output.write_bytes(b'previous')
    code, message = run_cli(main, command)
    assert code == 2 and output.name in message
    assert output.read_bytes() == b'previous'


@pytest.mark.parametrize('versions', [0, 2])
def test_bundle_requires_one_wheel_per_project(tmp_path: Path, wheels: Path, versions: int):
    wheel, = wheels.glob('kpex_plugin_palace-*')
    if versions == 0:
        wheel.unlink()
    else:
        copyfile(wheel, wheels / wheel.name.replace('1.0', '2.0'))
    output = tmp_path / 'batch.tar.gz'
    code, message = run_cli(main, [str(wheels), str(output), str(WORKFLOW)])
    assert code == 2 and 'kpex_plugin_palace' in message
    assert not output.exists()
