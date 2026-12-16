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

"""Package the host command, Docker build inputs and named calibration workflows."""

import argparse
import gzip
import hashlib
from io import BytesIO
from pathlib import Path
import re
import sys
import tarfile
from typing import Dict, Sequence


def _bundle(wheels: Path, output: Path, workflows: Sequence[Path]) -> Path:
    source = Path(__file__).resolve().parent
    inputs: Dict[str, Path] = {name: source / name for name in ('batch', 'Dockerfile', 'README.md')}
    for workflow in workflows:
        if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}\.pb\.json', workflow.name):
            raise ValueError(f'Expected NAME.pb.json with 1–64 letters, digits, "_" or "-" '
                             f'starting with a letter or digit: {workflow.name!r}')
        name = f'workflows/{workflow.name}'
        if name.casefold() in map(str.casefold, inputs):
            raise ValueError(f'Duplicate workflow name: {workflow.name}')
        inputs[name] = workflow
    for package in ('kpex', 'kpex_plugin_gmsh', 'kpex_plugin_palace'):
        pattern = f'{package}-*-py3-none-any.whl'
        matches = list(wheels.glob(pattern))
        if len(matches) != 1 or not re.fullmatch(r'[\w.+!-]+', matches[0].name, re.ASCII):
            raise ValueError(f'Expected exactly one {pattern} in {wheels}')
        wheel, = matches
        inputs[f'wheels/{wheel.name}'] = wheel

    # Hash the exact bytes being packed. Ignore host ownership, timestamps and
    # executable bits so that a second handoff of the same files is identical.
    files = {name: path.read_bytes() for name, path in sorted(inputs.items())}
    files['SHA256SUMS'] = ''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n'
                                  for name, data in files.items()).encode('utf-8')
    with output.open('xb') as stream, gzip.GzipFile(filename='', fileobj=stream, mode='wb', mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode='w') as archive:
            for name, data in files.items():
                member = tarfile.TarInfo(f'calibration-batch/{name}')
                member.mode = 0o755 if name == 'batch' else 0o644
                member.size = len(data)
                archive.addfile(member, BytesIO(data))
    return output


def main(arguments: Sequence[str]):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wheels', type=Path, help='Directory with one KPEX, Gmsh plugin and Palace plugin wheel')
    parser.add_argument('output', type=Path, metavar='OUTPUT.tar.gz', help='New archive path')
    parser.add_argument('workflows', type=Path, nargs='+', metavar='NAME.pb.json')
    args = parser.parse_args(arguments)
    try:
        print(_bundle(args.wheels, args.output, args.workflows))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main(sys.argv[1:])
