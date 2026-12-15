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

"""Supervise one isolated calibration batch operation in a private Docker container."""

import argparse
from pathlib import Path
import sys
from uuid import uuid4

from .batch_guard import run_guarded
from .validation import CalibrationError, validate_identifier


def dispatch(workflow: Path, output: Path, image: str, operation: str, task: str) -> int:
    if operation == 'solve':
        validate_identifier(task, 'Task')
    elif task:
        raise CalibrationError('Only solve accepts a task')
    name = task or operation
    attempt = output / 'attempts' / f'{name}-{uuid4().hex}'
    completed = output / 'evidence' / 'completed' / task
    if task and completed.exists():
        raise CalibrationError(f'{task} already completed, rerun preflight')
    command = [sys.executable, '-m', 'kpex.calibration.batch_workflow', str(workflow),
               str(output / 'evidence'), image, str(attempt), operation, task]
    status = run_guarded(command, attempt, maximum_bytes=5 * 1024 ** 3, timeout_seconds=1200)
    if status:
        print(f'{name} stopped, see {attempt}', file=sys.stderr)
        for path in (attempt / 'resources.txt', attempt / 'worker.log'):
            if path.exists():
                with path.open('rb') as stream:
                    stream.seek(max(0, path.stat().st_size - 2048))
                    print(stream.read().decode('utf-8', errors='replace'), file=sys.stderr)
    elif operation == 'solve':
        # The guard's final sample and exit status are part of success. Keep
        # interrupted attempts separate even if a collection already exists.
        attempt.rename(completed)
    else:
        print((attempt / 'worker.log').read_text(encoding='utf-8'), end='')
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('workflow', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('image')
    parser.add_argument('operation', choices=('preflight', 'solve', 'analyze'))
    parser.add_argument('task', nargs='?', default='')
    args = parser.parse_args()
    try:
        sys.exit(dispatch(**vars(args)))
    except (OSError, CalibrationError) as exc:
        parser.exit(2, f'{exc}\n')


if __name__ == '__main__':
    main()
