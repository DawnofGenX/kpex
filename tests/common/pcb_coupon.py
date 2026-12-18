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

"""Shared PCB coupon and native surface checks for export and capacitance tests."""

from __future__ import annotations

from pathlib import Path
from typing import Tuple, TYPE_CHECKING

from tests.common.exported_surfaces import exported_surface_summary

if TYPE_CHECKING:
    from kpex.fastercap.pex25d_exporter import FasterCapDeck


COUPON = """PEX25D 1.0 REQUIRES CAPABILITIES FINITE_REFERENCE,DIELECTRIC_SLABS
UNITS LENGTH um GRID 0.1
ELECTRICAL_REFERENCE NET GND EXTERIOR OPEN
DIELECTRIC_BACKGROUND air PERMITTIVITY 1
DIELECTRIC_SLAB core PERMITTIVITY 4.5 Z_OFFSETS -5 -1
DIELECTRIC_SLAB bond PERMITTIVITY 4.5 Z_OFFSETS -1 0
METAL copper Z_OFFSETS 0 1
CONDUCTOR A SIG
CONDUCTOR B GND
BOX CONDUCTOR A LAYER copper LL 0 0 UR 10 100
BOX CONDUCTOR B LAYER copper LL 20 0 UR 50 100
DOMAIN_BOX LL -45 -7 -5 UR 55 107 1
"""
WALLS = 'GROUNDED LL -45 -7 -12 UR 55 107 12'


def native_interfaces(deck: FasterCapDeck, surface: str, name: str) -> Tuple[float, ...]:
    path, = [Path(p) for p in deck.paths if p.endswith(f'_outside={surface}_net={name}.geo')]
    return exported_surface_summary({path.name: path.read_text(encoding='utf-8')})[path.name]
