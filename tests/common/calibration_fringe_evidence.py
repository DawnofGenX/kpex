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

"""Offline access to the archived fringe pilot runs."""

from pathlib import Path
from typing import Tuple

from tests.common.calibration_study_evidence import unpack_study_archive


FRINGE_EXAMPLE = Path(__file__).resolve().parents[2] / 'examples/calibration/sky130-fringe'


def unpack_fringe_pilot(tmp_path: Path, bundles: Tuple[str, ...]):
    root = FRINGE_EXAMPLE / 'evidence/fastercap-pilot'
    for bundle in bundles:
        unpack_study_archive(root / bundle, tmp_path)
