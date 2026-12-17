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

"""Case-insensitive SPICE name allocation for nets and label ports."""

from typing import Set


def unique_name(name: str, present_names: Set[str], separator: str = '$') -> str:
    """
    The name, or if it's present, the name with a number (e.g. vss$1),
    like KLayout's tl::unique_name, which its SPICE writer names the nets with,
    but regardless of case, as SPICE reads names (ngspice joins the nets a and A)

    :param present_names: the names taken, case-folded
    """
    if name.casefold() not in present_names:
        return name
    j = 0
    m = 1 << 30
    while m > 0:
        j += m
        if f"{name}{separator}{j}".casefold() not in present_names:
            j -= m
        m >>= 1
    return f"{name}{separator}{j + 1}"
