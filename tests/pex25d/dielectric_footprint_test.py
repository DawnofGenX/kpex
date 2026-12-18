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

"""Preserve material edges, islands and bores in finite dielectric slabs."""

from pathlib import Path
from typing import Any, FrozenSet

import klayout.db as kdb
import pytest

from kpex import pex25d
from kpex.pex25d.reader import ReadError
from kpex.pex25d.writer import write_pex25d_text
from kpex.plugin_api.v1 import PEX25DSceneExporter, SceneCapability, SolidKind, scene_solids
from tests.common.exported_surfaces import exported_surface_summary
from .pex25d_fixtures import read


FOOTPRINT = ('OUTER 0 0 8 0 8 4 5 4 5 8 0 8 '
             'HOLE 1 1 1 3 3 3 3 1 '
             'OUTER 10 0 12 0 12 2 10 2')
SOURCE = f"""PEX25D 1.0 REQUIRES CAPABILITIES FINITE_REFERENCE,DIELECTRIC_SLABS,DIELECTRIC_SLAB_FOOTPRINTS
UNITS LENGTH um GRID 0.1
ELECTRICAL_REFERENCE EXTERIOR OPEN
DIELECTRIC_BACKGROUND air PERMITTIVITY 1
METAL copper Z_OFFSETS 2 3
CONDUCTOR A SIG
BOX CONDUCTOR A LAYER copper LL 0 0 UR 1 1
DIELECTRIC_SLAB core PERMITTIVITY 4.5 Z_OFFSETS -3 -1 {FOOTPRINT}
DOMAIN_MARGIN X 1 Y 1 Z 1
"""


def test_disjoint_regions_notch_and_hole_survive_text_binary_and_shared_solids():
    file = read(SOURCE)
    emitted = write_pex25d_text(file)
    assert read(emitted.decode('utf-8')) == file
    scene = pex25d.resolve(file, strict=True)
    assert type(scene).FromString(scene.SerializeToString()) == scene
    assert scene.dielectrics[0].footprint == file.dielectrics[0].slab.footprint
    assert len(scene.dielectrics[0].footprint.polygons) == 2
    assert len(scene.dielectrics[0].footprint.polygons[0].holes) == 1
    assert scene.domain.box.upper_right.x == 130 and scene.domain.box.upper_right.y == 90
    solids = scene_solids(scene, field_margin_um=0)
    core, = [s for s in solids.solids if s.kind == SolidKind.DIELECTRIC]
    prism, = core.prisms
    assert (prism.zlow, prism.zhigh) == (-30, -10)
    expected = ((kdb.Region(kdb.Box(0, 0, 80, 40)) + kdb.Region(kdb.Box(0, 40, 50, 80))
                 - kdb.Region(kdb.Box(10, 10, 30, 30))) + kdb.Region(kdb.Box(100, 0, 120, 20)))
    assert (prism.region ^ expected).is_empty()
    assert prism.region.area() == 5200


def test_native_deck_preserves_slab_volume_and_every_material_air_face(tmp_path: Path):
    scene = pex25d.resolve(read(SOURCE))
    written = pex25d.export(scene, 'fastercap', str(tmp_path), options={'delaunay_b': 0.0})
    interface, = [p for p in map(Path, written) if '_inside=' in p.name]
    data = exported_surface_summary({interface.name: interface.read_text(encoding='utf-8')})[interface.name]
    assert data[:6] == (0, 0, -3, 12, 8, -1)
    # End faces each have area 52. The notch, hole and island have perimeter 48.
    assert data[6] == 2*52 + 2*48
    assert abs(data[7]) == 52*2


def test_slab_aware_exporter_still_needs_footprint_support(tmp_path: Path):
    class RectangularSlabs(PEX25DSceneExporter):
        @classmethod
        def supported_capabilities(cls) -> FrozenSet[SceneCapability]:
            return frozenset({SceneCapability.FINITE_REFERENCE, SceneCapability.DIELECTRIC_SLABS})

    with pytest.raises(pex25d.ExportError, match='dielectric-slab-footprints'):
        pex25d.export_with_backend(RectangularSlabs(), pex25d.resolve(read(SOURCE)), 'legacy', str(tmp_path))


def test_legacy_uniform_slab_does_not_acquire_a_footprint():
    ordinary = SOURCE.replace(',DIELECTRIC_SLAB_FOOTPRINTS', '').replace(' ' + FOOTPRINT, '')
    scene = pex25d.resolve(read(ordinary))
    assert not scene.dielectrics[0].HasField('footprint')
    solids = scene_solids(scene, field_margin_um=0)
    core, = [s for s in solids.solids if s.kind == SolidKind.DIELECTRIC]
    assert core.prisms[0].region.area() == solids.field.area()
    with pytest.raises(ReadError):
        read(SOURCE.replace(',DIELECTRIC_SLAB_FOOTPRINTS', ''))


def grounded_footprint_scene() -> Any:
    text = SOURCE.replace('DOMAIN_MARGIN X 1 Y 1 Z 1', '').replace(
        'EXTERIOR OPEN', 'EXTERIOR GROUNDED LL -1 -1 -4 UR 13 9 4')
    return pex25d.resolve(read(text))


def test_grounded_walls_can_enclose_a_finite_slab_without_a_rectangular_material_window():
    scene = grounded_footprint_scene()
    assert scene.domain.HasField('geometry_bounds') and not scene.domain.HasField('box')
    assert scene.domain.geometry_bounds.upper_right.x == 120
    assert scene.electrical_reference.box.upper_right.x == 130


@pytest.mark.parametrize('which', ['empty', 'hole-outside', 'missing-capability', 'clips-material'])
@pytest.mark.parametrize('resolved', [False, True])
def test_bad_protobuf_footprint_rejected(which: str, resolved: bool):
    file = read(SOURCE)
    message = pex25d.resolve(file) if resolved else file
    slab = message.dielectrics[0] if resolved else message.dielectrics[0].slab
    if which == 'empty':
        del slab.footprint.polygons[:]
    elif which == 'hole-outside':
        for point in slab.footprint.polygons[0].holes[0].points:
            point.x += 1000
    elif which == 'missing-capability':
        message.required_capabilities.remove(pex25d.proto.capabilities.REQUIRED_CAPABILITY_DIELECTRIC_SLAB_FOOTPRINTS)
    else:
        box = message.domain.box if resolved else message.domain_box.box
        box.lower_left.x = box.lower_left.y = box.lower_left.z = -100
        box.upper_right.x, box.upper_right.y, box.upper_right.z = 100, 100, 100
    assert pex25d.validate(message).num_errors > 0


def test_binary_footprint_cannot_extend_past_wall_despite_stale_bounds():
    from kpex.pex25d.exporters import InvalidSceneError, validate_export_scene

    scene = grounded_footprint_scene()
    ring = scene.dielectrics[0].footprint.polygons[-1].outer
    ring.points[1].x = ring.points[2].x = 131
    restored = type(scene).FromString(scene.SerializeToString())
    assert pex25d.validate(restored, strict=True).num_errors
    with pytest.raises(InvalidSceneError):
        validate_export_scene(restored)
