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

"""Check the SPICE connections of metal resistors across GF180 vias (#802)."""

import math

import pytest

from kpex.netlist.spice_reader import SpiceReader
from kpex.rcx25.pex_mode import PEXMode
from tests.common.pdk_test_config import PDKName, PDKTestConfig
from tests.rcx25.rcx25_test_helpers import RCX25Extraction, effective_resistance, netlist_path_of, resistances_of


@pytest.mark.parametrize('mode', [PEXMode.CC, PEXMode.RC])
@pytest.mark.parametrize('cell, model, pin, has_bottom_pin', [
    # The Metal5 resistor uses the top-metal terminal layer. Its B lead goes through Via4 to Metal4.
    ('r_tm11k_via4', 'tm11k', 'B', False),
    # The same lead crosses FuseTop before its Via4, or reaches T on Metal5 without an ordinary Via4.
    ('tm11k_lead_over_mim', 'tm11k', 'B', True),
    ('tm11k_to_mim_top', 'tm11k', 'T', True),
    # On a five-metal stack, Via2 lies below both MIM plates. Via3 reaches the Metal4 bottom plate.
    ('r_rm3_via2_under_mim', 'rm3', 'B', False),
    ('r_rm3_via3_under_mim', 'rm3', 'B', False),
])
def test_metal_resistor_via_connects_to_pin(cell: str, model: str, pin: str, has_bottom_pin: bool, mode: PEXMode):
    extraction = RCX25Extraction(PDKTestConfig(PDKName.GF180MCUD), mode, blackbox=False)
    cli = extraction.run_kpex('test_patterns', cell + '.gds.gz')
    circuit, = SpiceReader().read(netlist_path_of(cli)).subcircuits
    device, = [element for element in circuit.elements if element.kind == 'X']
    assert device.model == model
    assert {'A', pin}.issubset(circuit.ports)
    if has_bottom_pin:
        assert 'BOT' in circuit.ports
    if mode == PEXMode.CC:
        assert device.nodes == ['A', pin]
        return

    # In RC mode the terminals are internal nodes. The routes to B include a 4.5 ohm cut
    # and two metal leads. The route to T stays on Metal5 and must not go through a via.
    lead_a, lead_b = device.nodes
    resistances = resistances_of(circuit)
    assert 0 < effective_resistance(resistances, 'A', lead_a) < math.inf
    to_pin = effective_resistance(resistances, pin, lead_b)
    if pin == 'T':
        assert 0 < to_pin < 4.5
    else:
        assert 4.5 < to_pin < math.inf
    assert math.isinf(effective_resistance(resistances, 'A', pin))
    if has_bottom_pin:
        assert math.isinf(effective_resistance(resistances, pin, 'BOT'))
