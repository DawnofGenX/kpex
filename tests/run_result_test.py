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

"""
The result file of a kpex run, written when the run ends, with the exit code the process ends with
"""

from __future__ import annotations

from contextlib import nullcontext
import json
import os
from pathlib import Path
import stat
from typing import *

import allure
import pytest

from kpex.log import error, warning
from kpex.pex25d.diagnostics import ExitCode
from kpex.run_result import RESULT_FILE_NAME, RunResult, Stage


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Result File")
@pytest.mark.skipif(os.name != 'posix', reason='POSIX permission bits')
@pytest.mark.parametrize('mask', [0o002, 0o027, 0o077])
def test_both_result_files_follow_umask_on_every_write(tmp_path: Path, mask: int):
    result = RunResult(run_dir=str(tmp_path), out_result_path=str(tmp_path / 'other' / 'run.json'))
    previous = os.umask(mask)
    try:
        # Even the last stage replaces both copies. Match ordinary output creation each time.
        for stage in (Stage.ARGUMENTS, Stage.DONE):
            result.enter(stage)
            for path in (tmp_path / RESULT_FILE_NAME, tmp_path / 'other' / 'run.json'):
                assert stat.S_IMODE(path.stat().st_mode) == 0o666 & ~mask
                assert json.loads(path.read_text(encoding='utf-8'))['stage'] == stage
    finally:
        os.umask(previous)


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Result File")
def test_result_write_preserves_existing_hard_link(tmp_path: Path):
    # Even the first write could truncate an input linked to the former temporary name (#810).
    original = tmp_path / 'input'
    original.write_bytes(b'keep')
    link = tmp_path / f'{RESULT_FILE_NAME}.tmp'
    link.hardlink_to(original)
    assert RunResult(run_dir=str(tmp_path)).write()
    assert original.read_bytes() == b'keep'
    assert link.samefile(original)


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Result File")
def test_failed_result_replacement_leaves_no_temporary_file(tmp_path: Path):
    destination = tmp_path / RESULT_FILE_NAME
    destination.mkdir()
    assert not RunResult(run_dir=str(tmp_path)).write()
    assert list(tmp_path.iterdir()) == [destination]


@pytest.mark.parametrize('published', [False, True])
def test_result_replacement_propagates_interrupt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, published: bool):
    destination = tmp_path / RESULT_FILE_NAME
    destination.write_text('{}', encoding='utf-8')
    replace = os.replace

    def interrupt(source: Path, target: Path):
        # A pending SIGINT can be delivered immediately after the system call succeeds.
        if published:
            replace(source, target)
        raise KeyboardInterrupt

    monkeypatch.setattr(os, 'replace', interrupt)
    with pytest.raises(KeyboardInterrupt):
        RunResult(run_dir=str(tmp_path)).write()
    assert list(tmp_path.iterdir()) == [destination]
    assert ('stage' in json.loads(destination.read_text(encoding='utf-8'))) == published


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Result File")
@pytest.mark.parametrize('end, exit_code, stage, errors', [
    (None, 0, 'done', []),
    (SystemExit(None), 0, 'done', []),
    (SystemExit(ExitCode.USAGE), 2, 'lvs', []),
    (SystemExit("message"), 1, 'lvs', []),  # NOTE: Python prints the message and exits with 1
    (ValueError("unexpected"), 1, 'lvs', ["ValueError: unexpected"]),  # NOTE: and the traceback
], ids=['return', 'exit', 'exit code', 'exit message', 'exception'])
def test_result_file_has_the_exit_code_of_the_process(end: Optional[BaseException], exit_code: int, stage: str,
                                                      errors: List[str], tmp_path):
    result = RunResult(run_dir=str(tmp_path))
    with pytest.raises(type(end)) if end is not None else nullcontext():
        with result.recording():
            result.stage = Stage.LVS
            warning("a warning")
            if end is not None:
                raise end
    error("an error after the run")
    with open(tmp_path / RESULT_FILE_NAME, encoding='utf-8') as f:
        written = json.load(f)
    assert (written['exit_code'], written['stage'], written['warnings'], written['errors']) == \
           (exit_code, stage, ["a warning"], errors)
