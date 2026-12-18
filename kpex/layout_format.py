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
The kinds of layout that --layout takes, told apart by their content, as KLayout tells its stream formats apart.
No suffix rule: layouts without a suffix, with another one (e.g. .gds2) or with a wrong one read today
"""

from enum import Enum
from pathlib import Path
from typing import Final, Tuple


class LayoutFormat(Enum):
    KLAYOUT = 'klayout'  # a layout that KLayout's reader detects, for LVS
    GERBER_JOB = 'gerber-job'  # a fabrication job of a PCB: a ZIP or directory of Gerber and Excellon files


# The local file header that a ZIP archive starts with, and the end of central directory record of an empty one
ZIP_SIGNATURES: Final[Tuple[bytes, ...]] = (b'PK\x03\x04', b'PK\x05\x06')

SUPPORTED_LAYOUT_FORMATS: Final[str] = (
    "kpex reads layouts that KLayout reads (GDS2, OASIS, CIF, DXF, LStream; LEF/DEF and MAG by suffix) "
    "and Gerber fabrication jobs (a ZIP or directory of Gerber X2/RS-274X and Excellon files)")


def layout_format(path: Path) -> LayoutFormat:
    """
    :return: a directory or ZIP archive is a Gerber fabrication job, anything else is left to KLayout's reader,
             which detects its stream format, or reports it as unknown
    :raise OSError: if the path can't be read
    """
    if path.is_dir():
        return LayoutFormat.GERBER_JOB
    with path.open('rb') as stream:
        signature = stream.read(4)
    return LayoutFormat.GERBER_JOB if signature in ZIP_SIGNATURES else LayoutFormat.KLAYOUT
