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

"""Overlap capacitance and exclusion weighting independent of geometry operations."""

import math

import allure
import pytest

from kpex.rcx25.c.capacitance_integrals import _clipped_overlap_capacitance, _overlap_capacitance
from tests.common.cli_runner import run_python_script
from tests.common.numeric_assertions import approx

pytestmark = allure.parent_suite('Unit Tests')


@pytest.mark.parametrize('area,dbu,coefficient,expected', [
    (0, 0.125, 64.0, 0.0),
    (1, 0.125, 64.0, 0.001),
    (2, 0.125, 64.0, 0.002),
    (1_000_000, 0.001, 125.0, 0.125),
    (1_000_000, 0.002, 125.0, 0.5),
    (1_000_000, 0.002, 0.0, 0.0),
])
def test_unshielded_overlap_in_femtofarads(area: int, dbu: float, coefficient: float, expected: float):
    # Doubling the database unit at the same integer area quadruples the physical area.
    assert _overlap_capacitance(area, dbu, coefficient) == approx(expected)


def test_clipped_overlap_uses_the_original_area():
    # Keep the original denominator even when one of the parts is excluded.
    values = [_clipped_overlap_capacitance(3.0, 8, part) for part in (0, 1, 7, 8)]
    assert values == [0.0, 0.375, 2.625, 3.0]
    assert math.fsum(values[1:3]) == values[-1]


def test_overlap_retains_rounding_of_extraction():
    # With these inputs converting aF first or multiplying by a rounded area
    # fraction changes the last bit of the saved capacitance.
    assert _overlap_capacitance(5, 0.003, 12.3) == 5.535000000000001e-7
    assert _clipped_overlap_capacitance(11.0, 5, 3) == 6.6000000000000005


def test_overlap_without_klayout():
    check = run_python_script("""
import sys
sys.modules['klayout'] = None
from kpex.rcx25.c.capacitance_integrals import _clipped_overlap_capacitance, _overlap_capacitance
whole = _overlap_capacitance(16, 0.25, 500.0)
assert _clipped_overlap_capacitance(whole, 16, 4) == 0.125
""")
    assert check.returncode == 0, check.stderr
