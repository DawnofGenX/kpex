#
# --------------------------------------------------------------------------------
# SPDX-FileCopyrightText: 2024-2025 Martin Jan Köhler and Harald Pretl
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
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
from pathlib import Path
import math
import os
from numbers import Real
import re
import threading
from typing import *

from ..log import (
    info,
    # warning,
    rule,
    subproc,
)
from ..common.capacitance_matrix import CapacitanceMatrix
from .fastercap_error import FasterCapError, FasterCapExecutionError, FasterCapTimeoutError, FasterCapCancelledError


if TYPE_CHECKING:
    from packaging.version import Version
    from ..common.solver_runner import SolverInputs, SolverRunResult


# NOTE: the exit codes of FasterCap 6.2 (see the README of iic-jku/FasterCap), earlier versions exit 0 or 1.
#       75 fails the run too, as the matrix it prints, the one of the last iteration, misses the tolerance
FASTERCAP_EXIT_CODE_MEANINGS: Dict[int, str] = {
    1: "other error",
    64: "wrong command line",
    65: "the matrix has NaN or infinite entries",
    66: "the input file can't be opened",
    71: "out of memory",
    74: "the input can't be read",
    75: "GMRES didn't converge",
    97: "the run can't go out-of-core",
    98: "unexpected exception",
    125: "stopped, e.g. by Ctrl-C or SIGTERM",
}


@dataclass(frozen=True)
class FasterCapRunResult:
    arguments: Tuple[str, ...]
    returncode: Optional[int]
    duration_seconds: float
    report_path: Optional[str] = None


def _supports_numerical_report(version: Optional['Version']) -> bool:
    from ..tool_version_constraints import FASTERCAP_NUMERICAL_REPORT
    return version is not None and FASTERCAP_NUMERICAL_REPORT.is_satisfied_by(version)


def _positive_finite(value: float, name: str):
    try:
        valid = (not isinstance(value, bool) and isinstance(value, Real)
                 and math.isfinite(value) and value > 0)
    except OverflowError:
        valid = False
    if not valid:
        raise FasterCapError(f'{name} must be finite and greater than zero')


def fastercap_arguments(exe_path: str, lst_file_path: str, log_path: str,
                        tolerance: Optional[float], d_coeff: float, ooc_condition: Optional[int],
                        auto_preconditioner: bool, galerkin_scheme: bool, jacobi_preconditioner: bool,
                        *, cwd: Optional[str] = None, mesh_refinement: Optional[float] = None,
                        gmres_tolerance: Optional[float] = None, report_path: Optional[str] = None) -> List[str]:
    report = _launch_report_path(report_path, log_path, cwd)
    return _fastercap_command(exe_path, lst_file_path, tolerance, d_coeff, ooc_condition,
                              auto_preconditioner, galerkin_scheme, jacobi_preconditioner,
                              mesh_refinement=mesh_refinement, gmres_tolerance=gmres_tolerance, report_path=report)


def _launch_report_path(report_path: Optional[str], log_path: str, cwd: Optional[str]) -> Optional[str]:
    if report_path is not None:
        if not isinstance(report_path, str) or not report_path or '"' in report_path:
            raise FasterCapError('report_path must be a nonempty path without double quotes')
        report_path = os.path.abspath(os.path.join(cwd or os.getcwd(), report_path))
        if os.path.lexists(report_path):
            raise FasterCapError(f"Numerical report already exists: {report_path}")
        if report_path == os.path.abspath(log_path):
            raise FasterCapError('Numerical report and console log must have different paths')
    return report_path


def _fastercap_command(exe_path: str, lst_file_path: str, tolerance: Optional[float],
                       d_coeff: float, ooc_condition: Optional[int], auto_preconditioner: bool,
                       galerkin_scheme: bool, jacobi_preconditioner: bool, *,
                       mesh_refinement: Optional[float], gmres_tolerance: Optional[float],
                       report_path: Optional[str]) -> List[str]:
    """Render already bound paths and controls without probing the launch filesystem."""
    if '"' in lst_file_path:
        raise FasterCapError('Input path cannot contain double quotes')
    if tolerance is None:
        if mesh_refinement is None or gmres_tolerance is None:
            raise FasterCapError('Manual refinement requires both mesh_refinement and gmres_tolerance')
        _positive_finite(mesh_refinement, 'mesh_refinement')
        _positive_finite(gmres_tolerance, 'gmres_tolerance')
        refinement_args = [f'-m{mesh_refinement}', f'-t{gmres_tolerance}']
    else:
        if mesh_refinement is not None or gmres_tolerance is not None:
            raise FasterCapError('Automatic tolerance cannot be combined with manual refinement controls')
        _positive_finite(tolerance, 'tolerance')
        refinement_args = [f'-a{tolerance}']
    args = [
        exe_path,
        '-b',                          # console mode, without GUI
        '-i',                          # Dump detailed time and memory information
        '-v',                          # Verbose output
        *refinement_args,
        f"-d{d_coeff}",                # Direct potential interaction coefficient to mesh refinement ratio
    ]

    if ooc_condition is not None:
        args += [f"-f{ooc_condition}"]
    
    if auto_preconditioner:
        args += ['-ap']

    if galerkin_scheme:
        args += ['-g']

    if jacobi_preconditioner:
        args += ['-pj']

    if report_path is not None:
        args += [f'--report={report_path}']
    # FasterCap joins argv and tokenizes it again. Literal quotes are required
    # inside this argument to preserve whitespace; subprocess still uses no shell.
    input_argument = f'"{lst_file_path}"' if any(c.isspace() for c in lst_file_path) else lst_file_path
    args += [input_argument]
    return args


def run_fastercap(exe_path: str,
                  lst_file_path: str,
                  log_path: str,
                  tolerance: Optional[float],
                  d_coeff: float,
                  ooc_condition: Optional[int],
                  auto_preconditioner: bool,
                  galerkin_scheme: bool,
                  jacobi_preconditioner: bool,
                  *,
                  timeout_seconds: Optional[float] = None,
                  cwd: Optional[str] = None,
                  env: Optional[Mapping[str, str]] = None,
                  mesh_refinement: Optional[float] = None,
                  gmres_tolerance: Optional[float] = None,
                  cancel_event: Optional[threading.Event] = None,
                  report_path: Optional[str] = None,
                  _inputs: Optional['SolverInputs'] = None) -> FasterCapRunResult:
    """Run and stream FasterCap, retaining the log on errors and timeouts.

    ``env`` is a complete child environment, as for ``subprocess.Popen``. A
    caller can copy its environment and set per-run thread limits without
    modifying other concurrent runs. Cancellation and deadlines stop the owned
    process tree. ``exe_path`` must not detach children into separate sessions.

    Automatic refinement uses ``tolerance`` and couples mesh and GMRES settings.
    To control them independently, pass ``tolerance=None`` and set both
    ``mesh_refinement`` and ``gmres_tolerance``. Mixing the modes is an error:
    FasterCap silently overrides manual controls when ``-a`` is present.
    """
    if timeout_seconds is not None:
        _positive_finite(timeout_seconds, 'timeout_seconds')
        if timeout_seconds > threading.TIMEOUT_MAX:
            raise FasterCapError(f'timeout_seconds must not exceed {threading.TIMEOUT_MAX:g} on this platform')
    args = fastercap_arguments(exe_path, lst_file_path, log_path, tolerance, d_coeff, ooc_condition,
                               auto_preconditioner, galerkin_scheme, jacobi_preconditioner,
                               cwd=cwd, mesh_refinement=mesh_refinement, gmres_tolerance=gmres_tolerance,
                               report_path=report_path)
    if report_path is not None:
        report_path = os.path.abspath(os.path.join(cwd or os.getcwd(), report_path))
    with _run_fastercap_command(args, log_path, report_path=report_path, inputs=_inputs, env=env,
                                timeout_seconds=timeout_seconds, cwd=cwd, cancel_event=cancel_event) as result:
        return FasterCapRunResult(result.arguments, result.returncode, result.duration_seconds,
                                  report_path if report_path and os.path.isfile(report_path) else None)


@contextmanager
def _run_fastercap_command(args: Sequence[str], log_path: str, *, report_path: Optional[str],
                           inputs: Optional['SolverInputs'], env: Optional[Mapping[str, str]],
                           timeout_seconds: Optional[float] = None, cwd: Optional[str] = None,
                           cancel_event: Optional[threading.Event] = None) -> Iterator['SolverRunResult']:
    """Let the caller bind its outputs before any completion logging can notify observers."""
    from ..common.solver_runner import run_solver, SolverExecutionError, SolverTimeoutError, SolverCancelledError

    info('Calling FasterCap')
    subproc(f"{' '.join(args)}, output file: {log_path}")
    rule('FasterCap Output')
    try:
        run = run_solver if inputs is None else inputs.run
        result = run(args, log_path, name='FasterCap', timeout_seconds=timeout_seconds,
                     cwd=cwd, env=env, cancel_event=cancel_event)
    except SolverExecutionError as exc:
        result = FasterCapRunResult(exc.result.arguments, exc.result.returncode, exc.result.duration_seconds,
                                    report_path if report_path and os.path.isfile(report_path) else None)
        kind = (FasterCapTimeoutError if isinstance(exc, SolverTimeoutError)
                else FasterCapCancelledError if isinstance(exc, SolverCancelledError) else FasterCapExecutionError)
        meaning = FASTERCAP_EXIT_CODE_MEANINGS.get(result.returncode)
        message = str(exc)
        if kind is FasterCapExecutionError and result.returncode not in (None, 0):
            message = (f'FasterCap failed with exit code {result.returncode}'
                       f"{f' ({meaning})' if meaning else ''} after {result.duration_seconds:.4g}s, "
                       f'see log file: {log_path}')
        raise kind(message, result=result) from exc
    else:
        yield result
    finally:
        rule()
    info(f'FasterCap succeeded after {result.duration_seconds:.4g}s')


def _solver_text(path: Path, sha256: Optional[str], *, errors: str = 'strict') -> str:
    """Check the very bytes being decoded, before any text-mode newline conversion."""
    data = path.read_bytes()
    if sha256 is not None and hashlib.sha256(data).hexdigest() != sha256:
        from ..common.artifacts import ArtifactError
        raise ArtifactError(f"Artifact '{path}' has changed (SHA256 mismatch)")
    return data.decode('utf-8', errors=errors)


def fastercap_parse_capacitance_matrix(log_path: str, *, _sha256: Optional[str] = None) -> CapacitanceMatrix:
    """Read the final complete square matrix; preserve native labels and signs."""
    try:
        lines = _solver_text(Path(log_path), _sha256).splitlines()
        starts = [i for i, line in enumerate(lines) if line.strip() == 'Capacitance matrix is:']
        if not starts:
            raise ValueError('no capacitance matrix')
        start = starts[-1]
        dimensions = re.fullmatch(r'Dimension (\d+) x (\d+)', lines[start + 1].strip())
        if dimensions is None:
            raise ValueError('invalid matrix dimensions')
        count, columns = map(int, dimensions.groups())
        if count <= 0 or count != columns or start + count + 2 > len(lines):
            raise ValueError('incomplete or nonsquare matrix')
        names: List[str] = []
        rows: List[List[float]] = []
        for line in lines[start + 2:start + 2 + count]:
            cells = line.split()
            if len(cells) != count + 1 or cells[0] in names:
                raise ValueError('invalid matrix row or repeated conductor label')
            names.append(cells[0])
            raw = [float(value) for value in cells[1:]]
            values = [value / 1e6 for value in raw]
            if any(value != 0 and scaled == 0 for value, scaled in zip(raw, values)):
                raise ValueError('matrix unit conversion underflows')
            if any(not math.isfinite(value) for value in values):
                raise ValueError('nonfinite matrix entry')
            rows.append(values)
        if any(line.startswith('Iteration number #') for line in lines[start + 2 + count:]):
            raise ValueError('unfinished iteration after final matrix')
        return CapacitanceMatrix(conductor_names=names, rows=rows)
    except (OSError, ValueError, IndexError) as exc:
        raise FasterCapError(f"Could not extract capacitance matrix from FasterCap log '{log_path}': {exc}") from exc
