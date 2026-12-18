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

"""Headless import through the public CLI and native panel export."""

from pathlib import Path

from google.protobuf.json_format import MessageToJson
import pytest

from kpex import pex25d
from kpex.plugin_api.v1 import region_of
from kpex_protobuf.kpex.gerber.coupon_import_pb2 import GerberCouponSettings
from tests.common.cli_runner import run_cli_process
from tests.common.exported_surfaces import exported_surface_summary
from tests.gerber.fixtures import board, box, image, upstream_fixture, write_job


@pytest.mark.parametrize('layers,preset,scenario,top_um', [
    (2, 'jlcpcb-2layer-1.6mm', 'd887', 1580),
    (4, 'JLC04161H-7628', 'fabrication', 1586.2),
])
def test_registered_copper_and_return_survive_import_and_export(
        tmp_path: Path, layers: int, preset: str, scenario: str, top_um: float):
    # Reuse the upstream clearance case, with separate return copper directly
    # beneath both pads. Losing the clearance or merging XY overlaps changes
    # the conductors or the areas of the exported copper/laminate interfaces.
    top = upstream_fixture('native' if layers == 4 else 'comment')
    ground = image('Copper,L2,Bot' if layers == 2 else 'Copper,L2,Inr',
                   '%TO.N,GND*%\nD10*\nX6000000Y4000000D03*\n%TD*%', definitions='%ADD10R,10X6*%')
    files = board(top, bottom=ground if layers == 2 else image('Copper,L4,Bot'))
    if layers == 4:
        files.update({'inner1.gbr': ground, 'inner2.gbr': image('Copper,L3,Inr')})
    source = tmp_path / 'job'
    source.mkdir()
    job = write_job(source, files, archive=layers == 4)
    settings = GerberCouponSettings(stack_preset=preset, material_scenario=scenario,
                                    hole_free=True, bare_board=True, air_below_um=500, air_above_um=500)
    settings.electrical_reference.net = 'GND'
    settings.electrical_reference.exterior = settings.electrical_reference.OPEN
    options = tmp_path / 'settings.pb.json'
    options.write_text(MessageToJson(settings), encoding='utf-8')
    path = tmp_path / 'coupon.pex25d'
    result = run_cli_process('kpex.pex25d', ['import', str(job), '--from', 'gerber', '--supporting',
                                             f'settings={options}', '-o', str(path)], timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    scene = pex25d.resolve(pex25d.read(str(path)), strict=True)
    assert not scene.HasField('ground_plane') and scene.electrical_reference.net == 'GND'
    # The four-layer return occupies In1. Its outer bottom foil is empty.
    bottom_nm = 35_000 if layers == 4 else 0
    assert scene.domain.box.lower_left.z == bottom_nm - 500_000
    assert scene.domain.box.upper_right.z == round((top_um + 500)*1000)
    expected = {'A': box(3, 3, 5, 5) - box(3.5, 3.5, 4.5, 4.5),
                'B': box(7, 3, 9, 5), 'GND': box(1, 1, 11, 7)}
    assert sorted(c.net for c in scene.conductors) == sorted(expected)
    ground_layer = 'B.Cu' if layers == 2 else 'In1.Cu'
    for conductor in scene.conductors:
        region, = conductor.regions
        assert region.layer == (ground_layer if conductor.net == 'GND' else 'F.Cu')
        assert (region_of(region) ^ expected[conductor.net]).is_empty()
    paths = pex25d.export(scene, 'fastercap', str(tmp_path / 'panels'), options={'delaunay_b': 0.0})
    copper = {p.name: p.read_text(encoding='utf-8') for p in map(Path, paths)
              if '_outside=(void)' not in p.name and p.name.endswith(('_net=A.geo', '_net=B.geo'))}
    surfaces = exported_surface_summary(copper)
    # Check each net separately. The summary also contains per-plane totals.
    assert {name.rsplit('=', 1)[1]: surfaces[name][6] for name in copper} == {
        'A.geo': 3_000_000, 'B.geo': 4_000_000}
