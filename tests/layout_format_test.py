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
The kind of a --layout by its content: a directory or ZIP archive is a Gerber fabrication job,
anything else is left to KLayout's reader, whatever its suffix
"""

from pathlib import Path
from typing import Dict
import zipfile

import allure
import pytest

from kpex.layout_format import LayoutFormat, layout_format
from tests.common.cli_runner import run_python_script


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Gerber")
@pytest.mark.parametrize('name, content, expected', [
    # A layout misnamed as an archive is still KLayout's, and an archive misnamed as a layout a job
    ('board.gds', b'PK\x03\x04', LayoutFormat.GERBER_JOB),
    ('board.zip', b'\x00\x06\x00\x02\x02\x58', LayoutFormat.KLAYOUT),
    ('inv.gds', b'%SEMI-OASIS\r\n', LayoutFormat.KLAYOUT),
    ('inv.gds.gz', b'\x1f\x8b\x08\x00', LayoutFormat.KLAYOUT),
    # The signature is 4 bytes: one short, or with the last byte changed, it is none
    ('short', b'PK\x03', LayoutFormat.KLAYOUT),
    ('other', b'PK\x03\x05', LayoutFormat.KLAYOUT),
    # A central directory record is in an archive, but doesn't start one
    ('record', b'PK\x01\x02', LayoutFormat.KLAYOUT),
    ('empty', b'', LayoutFormat.KLAYOUT),
], ids=['zip-named-gds', 'gds-named-zip', 'oasis', 'gzip', 'short-signature', 'other-signature',
        'central-directory', 'empty'])
def test_layout_format_by_content_not_by_suffix(name: str, content: bytes, expected: LayoutFormat, tmp_path: Path):
    path = tmp_path / name
    path.write_bytes(content)
    assert layout_format(path) == expected


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Gerber")
@pytest.mark.parametrize('members', [{}, {'F_Cu.gbr': 'G04 top*'}], ids=['empty', 'with-member'])
def test_zip_archive_and_directory_are_gerber_jobs(members: Dict[str, str], tmp_path: Path):
    # NOTE: an empty archive starts with its end of central directory record, not with a member
    archive = tmp_path / 'job'
    with zipfile.ZipFile(archive, 'w') as stream:
        for name, text in members.items():
            stream.writestr(name, text)
    directory = tmp_path / 'artwork'
    directory.mkdir()
    assert (layout_format(archive), layout_format(directory)) == (LayoutFormat.GERBER_JOB, LayoutFormat.GERBER_JOB)


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Gerber")
def test_missing_layout_is_an_os_error(tmp_path: Path):
    with pytest.raises(OSError):
        layout_format(tmp_path / 'missing.gds')


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Gerber")
def test_layout_format_loads_neither_klayout_nor_protobuf():
    result = run_python_script("import sys\n"
                               "import kpex.layout_format\n"
                               "loaded = sorted(m for m in sys.modules if m.split('.')[0] in ('klayout', 'kpex_protobuf'))\n"
                               "assert not loaded, loaded\n")
    assert result.returncode == 0, result.stderr
