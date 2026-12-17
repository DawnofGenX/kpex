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
"""Synthetic FasterCap evidence at the shared process-execution boundary."""

from pathlib import Path
from typing import Any, Callable, Sequence
import pytest
from kpex.common.artifacts import sha256_file
from kpex.common.solver_runner import (
    CapturedSolverLog, SolverRunResult, SolverExecutionError, SolverTimeoutError, SolverCancelledError,
)
from kpex.fastercap.fastercap_runner import FasterCapRunResult
from kpex.fastercap.fastercap_error import (
    FasterCapExecutionError, FasterCapTimeoutError, FasterCapCancelledError,
)


def install_calibration_solver(monkeypatch: pytest.MonkeyPatch, callback: Callable):
    def run(arguments: Sequence[str], log_path: str, **kwargs: Any) -> SolverRunResult:
        def outcome(run: FasterCapRunResult) -> SolverRunResult:
            path = Path(log_path)
            log = CapturedSolverLog(path.stat(), sha256_file(path))
            return SolverRunResult(tuple(arguments), run.returncode, run.duration_seconds, log)

        report = next((value.removeprefix('--report=') for value in arguments if value.startswith('--report=')), None)
        forwarded = {key: value for key, value in kwargs.items() if key not in ('name', '_inputs')}
        try:
            result = callback(arguments[0], arguments[-1].strip('"'), log_path,
                              report_path=report, **forwarded)
        except FasterCapExecutionError as exc:
            kind = (SolverTimeoutError if isinstance(exc, FasterCapTimeoutError)
                    else SolverCancelledError if isinstance(exc, FasterCapCancelledError) else SolverExecutionError)
            raise kind(str(exc), result=outcome(exc.result)) from exc
        return outcome(result)
    monkeypatch.setattr('kpex.common.solver_runner.run_solver', run)
