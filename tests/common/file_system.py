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


from pathlib import Path


def file_system_ignores_case(directory: Path) -> bool:
    """
    :param directory: an existing, writable one
    :return: whether its file system takes names that differ only in case for one file, as by default on macOS
             and Windows, unlike Linux: found by creating a file, independently of how the code under test probes
    """
    probe = directory / 'case-probe'
    probe.touch()
    try:
        return (directory / 'CASE-PROBE').exists()
    finally:
        probe.unlink()
