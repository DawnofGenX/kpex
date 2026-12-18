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

"""Inspect the native BEM surfaces and conductor identities of rectangular PCB coupons."""

import json
from pathlib import Path

import pytest

from kpex import pex25d
from kpex.fastercap.pex25d_exporter import FasterCapDeck, FasterCapSceneExporter
from tests.common.pcb_coupon import COUPON, WALLS, native_interfaces


def export(text: str, directory: Path) -> FasterCapDeck:
    scene = pex25d.resolve(pex25d.read_text(text.encode('utf-8')), strict=True)
    return FasterCapSceneExporter().export_deck(scene, output_dir_path=str(directory), prefix='pcb',
                                               options={'delaunay_b': 0.0})


@pytest.mark.parametrize('grounded', [False, True])
def test_native_copper_and_exterior(grounded: bool, tmp_path: Path):
    # The physical domain includes all the laminate. Its lateral edges end at
    # the proposed wall. Hence four *conductor/FR4* interfaces when grounded.
    deck = export(COUPON.replace('EXTERIOR OPEN', f'EXTERIOR {WALLS}') if grounded else COUPON, tmp_path)
    listing = Path(deck.list_file).read_text(encoding='utf-8')
    assert '* Finite reference conductor: GND' in listing
    # Even plain labels need the reference assignment outside the native deck.
    mapping = json.loads((tmp_path/'pcbbody_names.json').read_text(encoding='utf-8'))
    assert mapping['ground_net'] == 'GND'
    assert {row['solver_name'] for row in mapping['bodies']} == {'SIG', 'GND'}
    assert native_interfaces(deck, 'core', 'SIG')[:7] == (0, 0, 0, 10, 100, 0, 1000)
    assert native_interfaces(deck, 'core', 'GND')[:7] == (20, 0, 0, 50, 100, 0, 3000)
    # The remaining copper has its literal top, edges, thickness and area.
    assert native_interfaces(deck, '(void)', 'GND')[:7] == (20, 0, 0, 50, 100, 1, 3260)
    interfaces = [line.split() for line in listing.splitlines() if line.startswith('D ')]
    assert len(interfaces) == 1
    assert set(map(float, interfaces[0][2:4])) == {1, 4.5}
    geometry = [Path(p).read_text(encoding='utf-8') for p in deck.paths if p.endswith('.geo')]
    native_labels = [line.split()[2] for text in geometry for line in text.splitlines() if line.startswith('N ')]
    assert native_labels == deck.conductor_ids
    if grounded:
        assert '* Grounded enclosure conductor: KPEX_EXTERIOR' in listing
        assert deck.conductor_ids == ['KPEX_EXTERIOR', 'SIG', 'GND']
        assert native_interfaces(deck, 'core', 'KPEX_EXTERIOR')[:7] == (-45, -7, -5, 55, 107, 0, 2140)
        outer = native_interfaces(deck, '(void)', 'KPEX_EXTERIOR')
        assert outer[:6] == (-51, -13, -18, 61, 113, 18)
        # Exact areas of all six inner and outer faces, less the four laminate contacts.
        assert outer[6] == 2*(100*114 + (100 + 114)*24 + 112*126 + (112 + 126)*36) - 2140
    else:
        assert '* Exterior: OPEN' in listing and 'KPEX_EXTERIOR' not in listing
        assert set(deck.conductor_ids) == {'SIG', 'GND'}


def test_native_aliases_preserve_real_names_and_avoid_wall_collision(tmp_path: Path):
    source = COUPON.replace('EXTERIOR OPEN', f'EXTERIOR {WALLS}').replace('A SIG', 'A "/Channel A/FORCE"')
    source = source.replace('GND', 'KPEX_EXTERIOR')
    deck = export(source, tmp_path)
    mapping = json.loads((tmp_path/'pcbbody_names.json').read_text(encoding='utf-8'))
    names = {body['name']: body['solver_name'] for body in mapping['bodies']}
    shell = 'KPEX_EXTERIOR_'
    assert shell in deck.conductor_ids and names['/Channel A/FORCE'] in deck.conductor_ids
    assert names['KPEX_EXTERIOR'] == 'KPEX_EXTERIOR'
    listing = Path(deck.list_file).read_text(encoding='utf-8')
    assert '* Finite reference conductor: KPEX_EXTERIOR\n' in listing
    assert f'* Grounded enclosure conductor: {shell}\n' in listing
    assert '/Channel A/FORCE' not in listing
    assert all(Path(file).parent == tmp_path for file in deck.paths)


@pytest.mark.parametrize('source,reason', [
    (COUPON.replace('EXTERIOR OPEN', f'EXTERIOR {WALLS}')
     .replace('UR 50 100', 'UR 55 100'), 'touches the grounded enclosure'),
    (COUPON.replace('EXTERIOR OPEN', 'EXTERIOR GROUNDED LL -214748364 -200 -12 UR 214748364 200 12'),
     'exceeds the meshing grid'),
    (COUPON.replace('core PERMITTIVITY', '"unsafe/material" PERMITTIVITY'), 'filename-safe'),
])
def test_incompatible_enclosure_or_native_name_writes_nothing(source: str, reason: str, tmp_path: Path):
    out = tmp_path/'unused'
    with pytest.raises(pex25d.ExportError, match=reason):
        export(source, out)
    assert not out.exists()


@pytest.mark.parametrize('left', ['0', '10', '10.1'])
def test_finite_copper_needs_insulation_between_bodies(tmp_path: Path, left: str):
    # A flush edge shorts the nets. One free grid step makes separate bodies.
    text = COUPON.replace('LL 20 0', f'LL {left} 0')
    scene = pex25d.resolve(pex25d.read_text(text.encode('utf-8')))
    out = tmp_path / 'deck'
    exporter = FasterCapSceneExporter()
    if left == '10.1':
        deck = exporter.export_deck(scene, output_dir_path=str(out))
        assert set(deck.conductor_ids) == {'SIG', 'GND'}
    else:
        with pytest.raises(pex25d.ExportError, match='touch|overlap'):
            exporter.export_deck(scene, output_dir_path=str(out))
        assert not out.exists()


def test_no_phantom_matrix_axis_without_copper(tmp_path: Path):
    # A declared but undrawn conductor cannot produce a row in the solver report.
    out = tmp_path / 'deck'
    with pytest.raises(pex25d.ExportError, match='NC'):
        export(COUPON + 'CONDUCTOR spare NC\n', out)
    assert not out.exists()
