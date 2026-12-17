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
"""Bounded process execution shared by solver backends.

The caller owns resource isolation. This runner limits elapsed time and stops
non-detached descendants on cancellation; it does not impose a memory limit.
"""

from dataclasses import dataclass
from functools import partial
import hashlib
import math
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
from typing import Mapping, Optional, Sequence, Tuple, TYPE_CHECKING

from ..log import subproc

if TYPE_CHECKING:
    from kpex_protobuf.kpex.result.artifact_pb2 import ArtifactReference
    from kpex_protobuf.kpex.result.solver_execution_pb2 import SolverIdentity


@dataclass(frozen=True)
class CapturedSolverLog:
    """The file opened for capture and the bytes written to it."""

    identity: os.stat_result
    sha256: str

    def reference(self, path: Path, root: Path) -> 'ArtifactReference':
        from .artifacts import ArtifactError, artifact_reference

        entry = path.lstat()
        if not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1 or not os.path.samestat(entry, self.identity):
            raise ArtifactError(f"Captured solver log '{path}' was replaced or linked")
        reference = artifact_reference(path, root)
        if reference.sha256 != self.sha256:
            raise ArtifactError(f"Captured solver log '{path}' changed during execution")
        return reference


@dataclass(frozen=True)
class SolverRunResult:
    arguments: Tuple[str, ...]
    returncode: Optional[int]
    duration_seconds: float
    log: Optional[CapturedSolverLog] = None


class SolverExecutionError(Exception):
    def __init__(self, message: str, *, result: SolverRunResult):
        super().__init__(message)
        self.result = result


class SolverTimeoutError(SolverExecutionError):
    """The process exceeded its deadline."""


class SolverCancelledError(SolverExecutionError):
    """The owner cancelled the process."""


@dataclass(frozen=True)
class SolverInputs:
    """The executable and prepared files a successful run must still describe."""

    root: Path
    solver: 'SolverIdentity'
    artifacts: Sequence['ArtifactReference']
    invocation_path: Optional[str] = None

    def verify(self, executable: str, *, after_execution: bool = False):
        from .artifacts import ArtifactError, sha256_file, verify_artifacts

        verify_artifacts(self.root, self.artifacts)
        path = Path(self.solver.executable_path)
        # A shebang wrapper sees the invocation path as $0. Two symlinks to
        # identical bytes can dispatch differently, so check both names.
        try:
            selected = shutil.which(executable) if self.invocation_path is not None else executable
            matches = selected == (self.invocation_path or str(path)) and Path(selected).resolve() == path
        except (OSError, RuntimeError) as exc:
            raise ArtifactError(f"Cannot resolve solver executable '{executable}': {exc}") from exc
        if not matches or sha256_file(path) != self.solver.executable_sha256:
            phase = 'during' if after_execution else 'before'
            raise ArtifactError(f'Solver executable changed {phase} execution')

    def run(self, arguments: Sequence[str], log_path: str, *, name: str,
            timeout_seconds: Optional[float] = None, cwd: Optional[str] = None,
            env: Optional[Mapping[str, str]] = None,
            cancel_event: Optional[threading.Event] = None) -> SolverRunResult:
        """Check after command preparation. Preserve the process outcome if the final check fails."""
        from .artifacts import ArtifactError

        result = SolverRunResult(tuple(arguments), None, 0)
        try:
            self.verify(result.arguments[0])
            result = run_solver(result.arguments, log_path, name=name, timeout_seconds=timeout_seconds,
                                cwd=cwd, env=env, cancel_event=cancel_event,
                                _inputs=self)
            self.verify(result.arguments[0], after_execution=True)
        except (ArtifactError, OSError) as exc:
            raise SolverExecutionError(str(exc), result=result) from exc
        return result


def _stop_process(proc: subprocess.Popen, *, include_exited_group: bool = False):
    """Stop the owned process group, including non-detached solver children."""
    if proc.poll() is not None and not include_exited_group:
        proc.wait()
        return
    if os.name == 'posix':
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                pass
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            # Darwin's killpg excludes zombies and can return EPERM when only
            # exited members remain (xnu/bsd/kern/kern_sig.c, killpg1). The
            # group belongs to this child; never suppress denial for a live
            # leader, or apply this Darwin teardown rule on other platforms.
            if sys.platform != 'darwin' or proc.poll() is None:
                raise
    elif proc.poll() is None:
        # Windows has no POSIX process groups. taskkill /T terminates descendants.
        subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=5, check=False)
        if proc.poll() is None:
            proc.kill()
    proc.wait()


def _open_log_descriptor(path: str, flags: int, *, inputs: Optional[SolverInputs]) -> int:
    # Check the directory entry even on platforms without O_NOFOLLOW. Opening
    # a FIFO for writing could block before the process watchdog has started.
    try:
        entry = os.lstat(path)
    except FileNotFoundError:
        # Fail if a different entry takes the name before creation.
        flags |= os.O_EXCL
        entry = None
    if entry is not None and not stat.S_ISREG(entry.st_mode):
        raise OSError(f"Solver log must be a regular file: {path}")
    flags |= getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    fd = os.open(path, flags & ~os.O_TRUNC)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not os.path.samestat(info, os.lstat(path)):
            raise OSError(f"Solver log must be a regular file with a single name: {path}")
        # A log can also be the input itself, without a second directory entry.
        if inputs is not None and entry is not None:
            protected = [Path(inputs.solver.executable_path), *(inputs.root / item.path for item in inputs.artifacts)]
            for source in protected:
                if os.path.samestat(info, source.lstat()):
                    raise OSError(f"Solver log would overwrite '{source}'")
        os.ftruncate(fd, 0)
        return fd
    except BaseException:
        os.close(fd)
        raise


def run_solver(arguments: Sequence[str], log_path: str, *, name: str,
               timeout_seconds: Optional[float] = None, cwd: Optional[str] = None,
               env: Optional[Mapping[str, str]] = None,
               cancel_event: Optional[threading.Event] = None,
               _inputs: Optional[SolverInputs] = None) -> SolverRunResult:
    args = list(arguments)
    if not args or any(not isinstance(value, str) or not value or '\0' in value for value in args):
        raise ValueError('Solver arguments must be nonempty strings without NUL characters')
    if timeout_seconds is not None and (isinstance(timeout_seconds, bool)
            or not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= threading.TIMEOUT_MAX):
        raise ValueError('Solver timeout must be positive, finite and within the platform limit')
    if cancel_event is not None and cancel_event.is_set():
        raise SolverCancelledError(f'{name} cancelled before launch', result=SolverRunResult(tuple(args), None, 0))
    start = time.monotonic()
    timed_out = threading.Event()
    cancelled = threading.Event()
    finished = threading.Event()
    watchdog: Optional[threading.Thread] = None

    proc: Optional[subprocess.Popen] = None
    log_identity = None
    digest = hashlib.sha256()

    def outcome() -> SolverRunResult:
        log = CapturedSolverLog(log_identity, digest.hexdigest()) if log_identity is not None else None
        return SolverRunResult(tuple(args), proc.returncode if proc is not None else None,
                               time.monotonic() - start, log)

    # Open the log first: an unwritable log must not leave a running solver.
    try:
        log_file = open(log_path, 'wb', opener=partial(_open_log_descriptor, inputs=_inputs))
    except OSError as exc:
        raise SolverExecutionError(f'Could not open {name} log: {exc}', result=outcome()) from exc
    try:
        with log_file as f:
            log_identity = os.fstat(f.fileno())
            try:
                proc = subprocess.Popen(args,
                                        executable=_inputs.invocation_path if _inputs is not None else None,
                                        stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT,
                                        text=True,
                                        encoding='utf-8',
                                        errors='replace',
                                        cwd=cwd,
                                        env=env,
                                        start_new_session=os.name == 'posix')
            except OSError as exc:
                raise SolverExecutionError(f'Could not start {name}: {exc}', result=outcome()) from exc

            def watch_process():
                while not finished.wait(0.02):
                    if cancel_event is not None and cancel_event.is_set():
                        cancelled.set()
                        _stop_process(proc, include_exited_group=True)
                        return
                    if timeout_seconds is not None and time.monotonic() - start >= timeout_seconds:
                        timed_out.set()
                        _stop_process(proc, include_exited_group=True)
                        return

            try:
                if timeout_seconds is not None or cancel_event is not None:
                    watchdog = threading.Thread(target=watch_process, daemon=True)
                    watchdog.start()
                while True:
                    line = proc.stdout.readline()
                    if not line:
                        break
                    # Keep text-mode line endings and hash exactly the bytes sent to the descriptor.
                    data = line.replace('\n', os.linesep).encode('utf-8')
                    f.write(data)
                    f.flush()
                    digest.update(data)
                    subproc(line.rstrip('\r\n'))
                proc.wait()
            finally:
                finished.set()
                if watchdog is not None and watchdog.ident is not None:
                    watchdog.join()
                try:
                    _stop_process(proc)
                finally:
                    proc.stdout.close()
    except OSError as exc:
        raise SolverExecutionError(f'Could not capture {name} output: {exc}', result=outcome()) from exc

    result = outcome()

    if cancelled.is_set():
        raise SolverCancelledError(f'{name} cancelled, see log file: {log_path}', result=result)
    if timed_out.is_set():
        raise SolverTimeoutError(
            f'{name} exceeded timeout of {timeout_seconds:g}s after {result.duration_seconds:.4g}s, '
            f'see log file: {log_path}', result=result)
    if proc.returncode != 0:
        raise SolverExecutionError(f'{name} failed with exit code {proc.returncode}; see log file: {log_path}', result=result)
    return result
