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

from contextlib import contextmanager
from io import TextIOWrapper
import os
from pathlib import Path
import shutil
from typing import BinaryIO, Iterator
from uuid import uuid4


@contextmanager
def _atomic_output(path: str) -> Iterator[BinaryIO]:
    """Replace a complete file with the permissions of an ordinary new output."""
    temporary = Path(path).parent / f'.kpex-{uuid4().hex}.tmp'
    # Exclusive creation applies the process umask. Clean up only what we created.
    stream = temporary.open('xb')
    try:
        with stream:
            yield stream
        os.replace(temporary, path)  # close first on Windows
    except BaseException:
        # An interrupt can arrive after the rename has already succeeded.
        temporary.unlink(missing_ok=True)
        raise


def write_text_atomically(path: str, text: str):
    with _atomic_output(path) as output, TextIOWrapper(output, encoding='utf-8') as stream:
        stream.write(text)


def copy_file_atomically(source: str, destination: str):
    """Copy the contents without inheriting the source or previous destination mode."""
    with open(source, 'rb') as stream, _atomic_output(destination) as output:
        shutil.copyfileobj(stream, output)
