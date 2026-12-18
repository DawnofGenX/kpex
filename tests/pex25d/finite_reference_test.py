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

"""Reference copper and the exterior remain separate through each representation."""

from pathlib import Path
from typing import Any, FrozenSet, List

import pytest

from kpex import pex25d
from kpex.pex25d.exporters import InvalidSceneError, validate_export_scene
from kpex.pex25d.artifact import ArtifactFormat, ArtifactKind, ArtifactSpec
from kpex.pex25d.codec import load_artifact, save_artifact
from kpex.pex25d.reader import ReadError
from kpex.pex25d.resolver import resolve
from kpex.pex25d.validator import validate
from kpex.pex25d.writer import write_pex25d_text
from kpex.plugin_api.v1 import PEX25DSceneExporter, SceneCapability, SolidKind, scene_solids
from .pex25d_fixtures import MINIMAL, codes, film, read, replacing


COPLANAR = """PEX25D 1.0-rc2 REQUIRES CAPABILITIES FINITE_REFERENCE
UNITS LENGTH um GRID 0.1
ELECTRICAL_REFERENCE NET "Local GND" EXTERIOR OPEN
DIELECTRIC_BACKGROUND air PERMITTIVITY 1
METAL F.Cu Z_OFFSETS -1 1
CONDUCTOR A "/Channel A/FORCE"
CONDUCTOR left "Local GND"
CONDUCTOR right "Local GND"
BOX CONDUCTOR A LAYER F.Cu LL 0 0 UR 10 100
BOX CONDUCTOR left LAYER F.Cu LL -40 0 UR -10 100
BOX CONDUCTOR right LAYER F.Cu LL 20 0 UR 50 100
TERMINAL signal CONDUCTOR A LAYER F.Cu KIND PIN LL 0 0 UR 10 1
DOMAIN_MARGIN X 5 Y 7 Z 3
"""


def test_coplanar_reference_in_air_round_trips_without_a_sheet(tmp_path: Path):
    original = read(COPLANAR)
    assert read(write_pex25d_text(original, comments=True).decode('utf-8')) == original
    scene = resolve(original, strict=True)
    artifact = ArtifactSpec(str(tmp_path/'coupon.scene.pb'), ArtifactKind.SCENE, ArtifactFormat.PB)
    save_artifact(scene, artifact)
    restored = load_artifact(artifact)
    assert restored == scene
    assert validate(restored, strict=True).num_errors == 0
    assert restored.electrical_reference.net == 'Local GND'
    assert restored.electrical_reference.exterior == restored.electrical_reference.OPEN
    assert [c.net for c in restored.conductors] == ['/Channel A/FORCE', 'Local GND', 'Local GND']
    assert [t.name for t in restored.conductors[0].terminals] == ['signal']
    assert not restored.HasField('ground_plane')
    assert restored.background.name == 'air' and restored.background.permittivity == 1
    assert (restored.domain.box.lower_left.z, restored.domain.box.upper_right.z) == (-40, 40)
    solids = scene_solids(restored, field_margin_um=0)
    assert [solid.kind for solid in solids.solids] == [SolidKind.CONDUCTOR] * 3
    assert [(s.prisms[0].zlow, s.prisms[0].zhigh) for s in solids.solids] == [(-10, 10)] * 3


def test_grounded_exterior_is_independent_of_finite_copper():
    original = read(COPLANAR.replace('NET "Local GND" EXTERIOR OPEN',
                                     'EXTERIOR GROUNDED LL -50 -15 -10 UR 65 115 10'))
    assert read(write_pex25d_text(original).decode('utf-8')) == original
    scene = resolve(original)
    assert scene.electrical_reference.exterior == scene.electrical_reference.GROUNDED
    assert not scene.electrical_reference.net
    assert [c.name for c in scene.conductors] == ['A', 'left', 'right']
    assert not scene.HasField('ground_plane')


@pytest.mark.parametrize('before,after,code', [
    (' REQUIRES CAPABILITIES FINITE_REFERENCE', '', 'PEX25D-E0280'),
    ('NET "Local GND"', 'NET undeclared', 'PEX25D-E0219'),
    ('NET "Local GND"', 'NET FLOATING', 'PEX25D-E0219'),
    ('NET "Local GND"', 'NET empty_copper', 'PEX25D-E0219'),
    ('DOMAIN_MARGIN X 5 Y 7 Z 3', 'DOMAIN_BOX LL -41 -1 0 UR 51 101 2', 'PEX25D-E0219'),
    ('DOMAIN_MARGIN X 5 Y 7 Z 3', 'DOMAIN_BOX LL -41 -1 -2 UR 51 101 0', 'PEX25D-E0219'),
    ('METAL F.Cu', 'GROUND_PLANE fake Z_OFFSETS -9 -8\nMETAL F.Cu', 'PEX25D-E0219'),
])
def test_bad_reference_and_two_sided_clearance(before: str, after: str, code: str):
    from kpex.pex25d.diagnostics import DiagnosticsReport

    report = DiagnosticsReport()
    text = replacing(before, after, COPLANAR) + 'CONDUCTOR unused empty_copper\n'
    try:
        message = read(text, report=report)
    except ReadError:
        pass
    else:
        validate(message, report=report)
    assert code in codes(report)


def test_two_sided_margin_at_lower_grid_limit():
    original = read(COPLANAR)
    original.metals[0].zlow = -(2 ** 63) + 1
    original.domain_margin.z = 1
    assert resolve(original).domain.box.lower_left.z == -(2 ** 63)
    original.domain_margin.z = 2
    assert 'PEX25D-E0251' in codes(validate(original))


@pytest.mark.parametrize('wall_record', [
    'GROUNDED', 'GROUNDED LL -40 -10 -3 UR 60 110',
    'OPEN LL -40 -10 -3 UR 60 110 3',
    # GRID 0.1: one grid step on either side of the signed 64-bit range.
    'GROUNDED LL -922337203685477580.9 -10 -3 UR 60 110 3',
    'GROUNDED LL -40 -10 -3 UR 922337203685477580.8 110 3',
])
def test_malformed_exterior_wall_is_rejected_by_reader(wall_record: str):
    with pytest.raises(ReadError):
        read(COPLANAR.replace('EXTERIOR OPEN', f'EXTERIOR {wall_record}'))


def test_wall_coordinates_round_trip_at_signed_grid_limits():
    text = COPLANAR.replace('EXTERIOR OPEN', 'EXTERIOR GROUNDED '
                            'LL -922337203685477580.8 -10 -10 UR 922337203685477580.7 110 10')
    original = read(text)
    assert read(write_pex25d_text(original).decode('utf-8')) == original
    walls = resolve(original).electrical_reference.box
    assert (walls.lower_left.x, walls.upper_right.x) == (-(2 ** 63), 2 ** 63 - 1)


def test_open_and_grounded_exterior_without_physical_window():
    text = COPLANAR.replace('DOMAIN_MARGIN X 5 Y 7 Z 3', '')
    assert validate(read(text)).num_errors == 0
    walls = 'GROUNDED LL -40 0 -2 UR 50 100 2'
    assert validate(read(text.replace('EXTERIOR OPEN', f'EXTERIOR {walls}'))).num_errors == 0
    outside = walls.replace('UR 50', 'UR 49.9')
    assert 'PEX25D-E0219' in codes(validate(read(text.replace('EXTERIOR OPEN', f'EXTERIOR {outside}'))))


def test_legacy_file_still_requires_ground_plane():
    original = read(MINIMAL)
    assert validate(original).num_errors == 0
    assert not resolve(original).HasField('electrical_reference')
    original.ClearField('ground_plane')
    assert 'PEX25D-E0210' in codes(validate(original))


def slab_file() -> Any:
    return read(COPLANAR.replace('CAPABILITIES FINITE_REFERENCE', 'CAPABILITIES FINITE_REFERENCE,DIELECTRIC_SLABS')
                + 'DIELECTRIC_SLAB core PERMITTIVITY 4.5 Z_OFFSETS -100 -1\n')


def test_moving_exterior_walls_keeps_copper_and_laminate_fixed():
    original = slab_file()
    ref = original.electrical_reference
    ref.exterior = ref.GROUNDED
    # Coincident, expressly authored wall and physical window.
    ref.box.lower_left.x, ref.box.lower_left.y, ref.box.lower_left.z = -450, -70, -1030
    ref.box.upper_right.x, ref.box.upper_right.y, ref.box.upper_right.z = 550, 1070, 40
    original_scene = resolve(original)
    assert original_scene.electrical_reference.box == original_scene.domain.box
    ref.box.lower_left.x -= 100
    ref.box.lower_left.z -= 200
    ref.box.upper_right.y += 300
    ref.box.upper_right.z += 400
    expanded_scene = resolve(read(write_pex25d_text(original).decode('utf-8')))
    assert expanded_scene.electrical_reference.box == ref.box
    assert expanded_scene.electrical_reference.box != original_scene.electrical_reference.box
    assert expanded_scene.domain == original_scene.domain
    first = scene_solids(original_scene, field_margin_um=0)
    second = scene_solids(expanded_scene, field_margin_um=0)
    assert first.field == second.field
    assert [s.name for s in second.solids] == [s.name for s in first.solids] == ['A', 'left', 'right', 'core']
    for before, after in zip(first.solids, second.solids, strict=True):
        a, = before.prisms
        b, = after.prisms
        assert (a.zlow, a.zhigh) == (b.zlow, b.zhigh)
        assert (a.region ^ b.region).is_empty()
    assert first.solids[-1].prisms[0].region.area() == 1000 * 1140


@pytest.mark.parametrize('corners', [
    'LL 60 -10 -200 UR 60 110 3',   # zero width
    'LL -60 111 -200 UR 60 110 3',  # inverted Y
    'LL -60 -10 1 UR 60 110 -2',    # inverted Z
    'LL -44.9 -20 -200 UR 65 120 5',  # clips material only, all copper is inside
    'LL -60 -20 -200 UR 65 106.9 5',
    'LL -60 -20 -99.9 UR 65 120 5',
    'LL -60 -20 -200 UR 65 120 0.9',
    'LL -60 -20 -100 UR 65 120 5',  # bottom wall touches the laminate
    'LL -60 -20 -200 UR 65 120 1',   # top wall touches copper
])
def test_grounded_walls_enclose_physical_window_and_leave_vertical_clearance(corners: str):
    original = slab_file()
    original.domain_margin.z = 0  # physical window exactly flush with stack
    assert validate(original).num_errors == 0
    text = write_pex25d_text(original).decode('utf-8').replace('EXTERIOR OPEN', f'EXTERIOR GROUNDED {corners}')
    assert 'PEX25D-E0219' in codes(validate(read(text)))


def test_foreign_scene_cannot_reinterpret_electrical_walls_as_the_physical_window():
    scene = resolve(slab_file())
    ref = scene.electrical_reference
    ref.box.CopyFrom(scene.domain.box)
    assert 'PEX25D-E0219' in codes(validate(scene))  # OPEN cannot have walls
    ref.exterior = ref.GROUNDED
    assert validate(scene).num_errors == 0
    scene.ClearField('domain')
    assert 'PEX25D-E0219' in codes(validate(scene))  # no physical limit for the slab


def test_margins_include_entire_laminate_even_below_finite_copper():
    original = slab_file()
    assert read(write_pex25d_text(original).decode('utf-8')) == original
    scene = resolve(original, strict=True)
    assert validate(scene, strict=True).num_errors == 0
    assert (scene.domain.geometry_bounds.lower_left.z, scene.domain.box.lower_left.z) == (-10, -1030)
    dielectric, = scene.dielectrics
    assert (dielectric.zlow, dielectric.zhigh, dielectric.permittivity) == (-1000, -10, 4.5)
    assert not dielectric.root and not dielectric.wraps and not dielectric.wrap_depth
    solids = scene_solids(scene, field_margin_um=0)
    core, = [s for s in solids.solids if s.kind == SolidKind.DIELECTRIC]
    assert (core.prisms[0].zlow, core.prisms[0].zhigh) == (-1000, -10)


@pytest.mark.parametrize('resolved', [False, True])
def test_slab_and_reference_semantics_require_independent_capabilities(resolved: bool):
    original = slab_file()
    message = resolve(original) if resolved else original
    for missing in list(message.required_capabilities):
        message.required_capabilities.remove(missing)
        assert 'PEX25D-E0280' in codes(validate(message))
        message.required_capabilities.append(missing)


@pytest.mark.parametrize('high,valid', [(-10, False), (0, False), (1, True)])
def test_positive_slab_height_in_file_and_binary_scene(high: int, valid: bool):
    original = slab_file()
    scene = resolve(original)
    scene.dielectrics[0].zlow = original.dielectrics[0].slab.zlow = 0
    scene.dielectrics[0].zhigh = original.dielectrics[0].slab.zhigh = high
    for message in (original, scene):
        assert ('PEX25D-E0214' in codes(validate(message))) == (not valid)


def test_slab_boundaries_may_touch_but_may_not_overlap():
    original = slab_file()
    copy = original.dielectrics.add()
    copy.CopyFrom(original.dielectrics[0])
    copy.name = 'prepreg'
    copy.slab.zlow, copy.slab.zhigh = -2000, -1000
    assert validate(original).num_errors == 0
    copy.slab.zhigh += 1
    assert 'PEX25D-E0214' in codes(validate(original))


@pytest.mark.parametrize('problem', ['exterior', 'floating', 'domain', 'wraps'])
def test_foreign_scene_is_checked_before_interpretation(problem: str):
    scene = resolve(slab_file())
    if problem == 'exterior':
        scene.electrical_reference.exterior = 99
    elif problem == 'floating':
        for c in scene.conductors:
            if c.net == 'Local GND':
                c.floating = True
    elif problem == 'domain':
        scene.electrical_reference.exterior = scene.electrical_reference.GROUNDED
        scene.ClearField('domain')
    else:
        scene.dielectrics[0].wraps = 'F.Cu'
    assert validate(scene).num_errors > 0


def test_named_foil_and_terminal_references_survive_a_text_round_trip():
    # A long terminal or conductor can force continuation even inside a single
    # clause. A space followed by '#' in a quoted label is part of the name.
    label = 'top #1 ' + 'signal return ' * 8
    original = read(COPLANAR.replace('F.Cu', '"front # copper"').replace('CONDUCTOR A', f'CONDUCTOR "{label}"'))
    original.metal_resistances.add(metal='front # copper', sheet=0.1)
    assert read(write_pex25d_text(original, comments=True).decode('utf-8')) == original
    scene = resolve(original, strict=True)
    assert scene.conductors[0].name == label
    assert scene.conductors[0].regions[0].layer == 'front # copper'


def test_binary_scene_must_preserve_unique_material_names():
    scene = resolve(slab_file())
    duplicate = scene.dielectrics.add()
    duplicate.CopyFrom(scene.dielectrics[0])
    duplicate.zlow, duplicate.zhigh = -10, -5
    duplicate.permittivity = 1
    assert 'PEX25D-E0202' in codes(validate(scene))


@pytest.mark.parametrize('bad', ['wraps', 'missing'])
def test_slab_cannot_drop_invalid_parameters_on_write(bad: str):
    from kpex.pex25d.writer import WriteError
    original = slab_file()
    slab = original.dielectrics[0]
    if bad == 'wraps':
        slab.wraps = 'F.Cu'
    else:
        slab.ClearField('slab')
    with pytest.raises(WriteError, match='slab'):
        write_pex25d_text(original)


@pytest.mark.parametrize('which', ['left', 'signal'])
def test_floating_flag_must_match_each_conductors_net(which: str):
    scene = resolve(read(COPLANAR))
    # There is still a valid return on the right, so testing mere existence
    # of non-floating copper on the reference net misses the split.
    conductor = scene.conductors[1 if which == 'left' else 0]
    conductor.ClearField('terminals')  # Avoid the separate floating-pin diagnostic.
    conductor.floating = True
    restored = type(scene).FromString(scene.SerializeToString())
    assert 'PEX25D-E0219' in codes(validate(restored, strict=True))
    with pytest.raises(InvalidSceneError):
        validate_export_scene(restored)


@pytest.mark.parametrize('wall,gap', [(False, -1), (False, 0), (False, 1), (True, 0), (True, 1)])
def test_finite_contacts_checked_before_backend_invocation(tmp_path: Path, wall: bool, gap: int):
    # The backend records dispatch but never asks for shared solids. A short
    # at just one grid edge must stop export before it can create a deck.
    class Recorder(PEX25DSceneExporter):
        @classmethod
        def supported_capabilities(cls) -> FrozenSet[SceneCapability]:
            return frozenset({SceneCapability.FINITE_REFERENCE})

        def export(self, scene: Any, **kwargs: Any) -> List[str]:
            out.mkdir()
            return [str(out)]

    if wall:
        source = COPLANAR.replace('DOMAIN_MARGIN X 5 Y 7 Z 3', '')
        source = source.replace('LL -40 0', 'LL -40 2').replace('LL 20 0', 'LL 20 2')
        source = source.replace('EXTERIOR OPEN', f'EXTERIOR GROUNDED LL -50 {-gap / 10:g} -2 UR 60 110 2')
    else:
        source = COPLANAR.replace('LL 20 0', f'LL {10 + gap / 10:g} 0')
    file = read(source)
    scene = resolve(file)
    out = tmp_path / 'deck'
    if gap > 0:
        assert not validate(file, strict=True).num_errors and not validate(scene, strict=True).num_errors
        assert pex25d.export_with_backend(Recorder(), scene, 'test', str(out)) == [str(out)]
    else:
        with pytest.raises(InvalidSceneError):
            pex25d.export_with_backend(Recorder(), scene, 'test', str(out))
        assert not out.exists()
        assert validate(file, strict=True).num_errors and validate(scene, strict=True).num_errors
        with pytest.raises(pex25d.ResolveError):
            resolve(file, strict=True)


@pytest.mark.parametrize('from_margin', [True, False])
def test_scene_box_cannot_cut_through_return_copper(from_margin: bool):
    scene = resolve(slab_file())
    if not from_margin:
        scene.domain.origin = scene.domain.ORIGIN_DOMAIN_BOX
    scene.domain.box.lower_left.x = -400
    assert not validate(scene, strict=True).num_errors
    # The stored geometry bounds may be stale in a serialized scene.
    scene.domain.geometry_bounds.lower_left.x = -399
    scene.domain.box.lower_left.x = -399
    restored = type(scene).FromString(scene.SerializeToString())
    assert validate(restored, strict=True).num_errors
    with pytest.raises(InvalidSceneError):
        validate_export_scene(restored)


def coated_coplanar(grounded: bool = True) -> Any:
    source = COPLANAR.replace('DOMAIN_MARGIN X 5 Y 7 Z 3', '')
    if grounded:
        source = source.replace('EXTERIOR OPEN', 'EXTERIOR GROUNDED LL -43 -3 -2 UR 53 103 2')
    return read(source + 'DIELECTRIC_CONFORMAL coat WRAPS F.Cu PERMITTIVITY 3 THICKNESS_OVER_WRAPPED 0.1 '
                'THICKNESS_BESIDE_WRAPPED 1 THICKNESS_ON_FIELD 0\n')


def rejected_binary_scene(scene: Any):
    restored = type(scene).FromString(scene.SerializeToString())
    assert validate(restored, strict=True).num_errors
    with pytest.raises(InvalidSceneError):
        validate_export_scene(restored)


@pytest.mark.parametrize('face', ['side', 'top'])
def test_film_cannot_grow_through_wall_using_stale_resolved_profile(face: str):
    scene = resolve(coated_coplanar(), strict=True)
    film, = scene.dielectrics
    assert (film.root, film.zhigh) == ('F.Cu', 11)
    # The solids builder follows WRAPS and actual thicknesses. At either
    # face it would grow one grid step through the enclosure.
    if face == 'side':
        film.thickness_beside_wrapped = 31
        film.ClearField('root')
    else:
        film.thickness_over_wrapped = 11
    rejected_binary_scene(scene)


def test_open_slab_implicit_field_cannot_clip_return_when_bounds_are_stale():
    file = slab_file()
    file.ClearField('domain_margin')
    scene = resolve(file, strict=True)
    assert scene.domain.geometry_bounds.lower_left.x == -400
    assert not scene.domain.HasField('box')
    scene.conductors[1].regions[0].boxes[0].lower_left.x -= 1
    rejected_binary_scene(scene)


@pytest.mark.parametrize('binary', [False, True])
def test_film_growth_rejects_coordinate_overflow_in_file_and_binary_scene(binary: bool):
    # The top edge in Y (1000 grid steps) is the limiting coordinate.
    # No native geometry operation is needed to validate signed 64-bit bounds.
    file = coated_coplanar(grounded=False)
    maximum = 2 ** 63 - 1
    film, = file.dielectrics
    film.conformal.thickness_beside_wrapped = maximum - 1000
    scene = resolve(file)
    assert scene.domain.geometry_bounds.upper_right.y == maximum
    assert not validate(scene).num_errors
    if binary:
        scene.dielectrics[0].thickness_beside_wrapped += 1
        rejected_binary_scene(scene)
    else:
        film.conformal.thickness_beside_wrapped += 1
        assert validate(file).num_errors
        with pytest.raises(pex25d.ResolveError):
            resolve(file)


def test_coating_top_overflow_is_reported_before_scene_assignment():
    file = coated_coplanar(grounded=False)
    maximum = 2 ** 63 - 1
    coat = file.dielectrics[0].conformal
    coat.thickness_over_wrapped = maximum - 10
    assert resolve(file).dielectrics[0].zhigh == maximum
    coat.thickness_over_wrapped += 1
    assert validate(file).num_errors
    with pytest.raises(pex25d.ResolveError):
        resolve(file)


def nested_films(inner_field: float, ceiling: float) -> Any:
    source = replacing('DOMAIN_MARGIN X 5 Y 7 Z 3', f'DOMAIN_BOX LL -45 -7 -1.5 UR 55 107 {ceiling}', COPLANAR)
    return read(source + film('inner', 'F.Cu', 0.1, 0.1, inner_field) + film('outer', 'inner', 0.2, 0.1, 2.6))


@pytest.mark.parametrize('inner_field', [2.3, 2.4, 2.5])
def test_outer_film_uses_separate_copper_and_field_tops(inner_field: float):
    # At 2.4 the spurious inner-field-plus-over value would just fit.
    # A further grid step still leaves the real outer surface unchanged.
    scene = resolve(nested_films(inner_field, 1.6), strict=True)
    outer = next(s for s in scene_solids(scene, field_margin_um=0).solids if s.name == 'outer')
    # Above copper the top is 10 + 1 + 2. On the field it is -10 + 26.
    assert sorted(p.zhigh for p in outer.prisms) == [13, 16, 16]
    assert scene.dielectrics[1].zhigh == max(p.zhigh for p in outer.prisms)
    with pytest.raises(pex25d.ResolveError):
        resolve(nested_films(inner_field, 1.5))


def test_binary_outer_film_accepts_actual_top_and_rejects_stale_top():
    scene = resolve(nested_films(2.5, 2.0))
    scene.dielectrics[1].zhigh = 16
    restored = type(scene).FromString(scene.SerializeToString())
    assert not validate(restored, strict=True).num_errors
    validate_export_scene(restored)
    scene.dielectrics[1].zhigh = 17
    rejected_binary_scene(scene)


def test_lateral_overflow_is_reported_once_for_each_input_form():
    file = coated_coplanar(grounded=False)
    minimum = -(2 ** 63)
    # A ten-step coating can touch the lower coordinate limit exactly.
    file.shapes[1].box.lower_left.x = minimum + 10
    scene = resolve(file)
    assert scene.domain.geometry_bounds.lower_left.x == minimum
    file.shapes[1].box.lower_left.x -= 1
    scene.conductors[1].regions[0].boxes[0].lower_left.x -= 1
    for message in (file, type(scene).FromString(scene.SerializeToString())):
        report = validate(message)
        assert [d.message for d in report.diagnostics if 'signed 64-bit' in d.message] == [
            'Finite geometry extends beyond signed 64-bit grid coordinates']
