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

import math
from pathlib import Path
from typing import Dict, List, Set, Tuple

from google.protobuf.json_format import MessageToJson, Parse
import klayout.db as kdb
import pytest

from kpex import pex25d
from kpex.pcb_stackup import load_board_stackup
from kpex.pex25d.pex25d_cli import Pex25DCLI
from kpex.plugin_api.v1 import ImporterError, region_of, scene_solids
from kpex_protobuf.kpex.gerber.coupon_import_pb2 import GerberCouponSettings
from kpex_protobuf.kpex.pex25d.pex25d_scene_pb2 import PEX25DScene
from tests.common.cli_runner import run_cli, run_cli_process
from tests.common.exported_surfaces import exported_surface_summary
from tests.gerber.fixtures import board, box, image, nc, rectangle, write_job


def four_layer_job() -> Dict[str, str]:
    # Unlabelled copper has an explicit coordinate seed on the trace. The other
    # F.Cu pad is an isolated floating island. The finite In1 return has a cutout.
    files = board(image('Copper,L1,Top', 'D10*\nX4000000Y4000000D03*\nX8000000Y4000000D03*'),
                  bottom=image('Copper,L4,Bot'))
    files['inner1.gbr'] = image('Copper,L2,Inr',
        'D10*\nX6000000Y4000000D03*\n%LPC*%\nD11*\nX2000000Y2000000D03*',
        definitions='%ADD10R,10X6*%\n%ADD11R,1X1*%')
    files['inner2.gbr'] = image('Copper,L3,Inr')
    return files


def coupon_settings() -> GerberCouponSettings:
    settings = GerberCouponSettings(stack_preset='JLC04161H-7628', material_scenario='fabrication',
                                    bare_board=True, hole_free=True, air_above_um=500, air_below_um=250)
    settings.electrical_reference.net = 'GND'
    settings.electrical_reference.exterior = settings.electrical_reference.OPEN
    settings.seeds.add(net='/Channel A/FORCE', layer=1, x_um=4000, y_um=4000)
    settings.seeds.add(net='GND', layer=2, x_um=6000, y_um=4000)
    return settings


def import_coupon(tmp_path: Path, inputs: Dict[str, str], settings: GerberCouponSettings,
                  **supporting: str) -> PEX25DScene:
    path = tmp_path / 'settings.pb.json'
    path.write_text(MessageToJson(settings), encoding='utf-8')
    archive = write_job(tmp_path, inputs, archive=True)
    file = pex25d.import_file(str(archive), 'gerber', supporting_files={'settings': str(path), **supporting})
    return pex25d.resolve(pex25d.read_text(pex25d.write_text(file)), strict=True)


def mask_sections(scene: PEX25DScene) -> Dict[Tuple[int, int], kdb.Region]:
    # Both presets have a distinct coating permittivity. The external field
    # margin must leave the finite material footprints unchanged.
    solids = scene_solids(scene, field_margin_um=1000)
    return {(p.zlow, p.zhigh): p.region for solid in solids.solids
            if solid.dielectric and solid.dielectric.permittivity == 3.8 for p in solid.prisms}


def test_cli_imports_named_and_floating_copper_from_a_fabrication_zip(tmp_path: Path):
    inputs = four_layer_job()
    inputs['board.gbrjob'] = '{"GeneralSpecs":{"LayerNumber":4,"BoardThickness":1.6},"FilesAttributes":[]}'
    # Legacy CAM has only an opaque name and no FileFunction. Match it using
    # an explicit archive-relative role, preserving the original member path.
    inputs['unidentified.gbr'] = inputs.pop('top.gbr').replace('%TF.FileFunction,Copper,L1,Top*%','')
    archive = write_job(tmp_path, inputs, archive=True)
    spec = coupon_settings()
    spec.file_mappings['batch/unidentified.gbr'].file_function = 'Copper,L1,Top'
    settings = tmp_path / 'settings.pb.json'
    settings.write_text(MessageToJson(spec), encoding='utf-8')
    dest = tmp_path / 'board.pex25d'
    with pytest.raises(SystemExit) as completion:
        Pex25DCLI().main(['pex25d', 'import', str(archive), '--from', 'gerber', '--supporting',
                          f'settings={settings}', '-o', str(dest)])
    assert completion.value.code == pex25d.ExitCode.OK
    scene = pex25d.resolve(pex25d.read(str(dest)), strict=True)
    assert scene.electrical_reference.net == 'GND' and not scene.HasField('ground_plane')
    assert all(not d.HasField('footprint') for d in scene.dielectrics)
    assert scene.units.grid_numerator == 1 and scene.units.grid_denominator == 1000
    assert (scene.domain.box.lower_left.z, scene.domain.box.upper_right.z) == (35_000 - 250_000, 2086200)
    assert scene.domain.box.upper_right.x == 12000000 and scene.domain.box.upper_right.y == 8000000
    bodies = {body.net: body for body in scene.conductors}
    assert set(bodies) == {'/Channel A/FORCE', 'GND', 'FLOATING'}
    expected = {
        '/Channel A/FORCE': ('F.Cu', box(3, 3, 5, 5)),
        'FLOATING': ('F.Cu', box(7, 3, 9, 5)),
        'GND': ('In1.Cu', box(1, 1, 11, 7) - box(1.5, 1.5, 2.5, 2.5)),
    }
    for net, (layer, copper) in expected.items():
        region, = bodies[net].regions
        assert region.layer == layer
        assert (region_of(region) ^ copper).is_empty(), net
    assert any(m.key == 'gerber_job_sha256' for m in scene.metadata)


@pytest.mark.parametrize('defect, message', [
    ('holes', 'No drill files'), ('mask', 'bare_board'), ('drill', 'declared drill-free'),
    ('reference', 'no identified copper'),
    ('wrong-stack', '4 copper layers'), ('numeric-seed', 'finite x_um and y_um'),
    ('negative-clearance', 'finite and nonnegative'),
    # An omitted material scenario is the stack's only one, which this stack has two of
    ('no-scenario', 'several material scenarios, select one: d887, fabrication')])
def test_import_rejects_unsupported_or_ambiguous_coupon_inputs(tmp_path: Path, defect: str, message: str):
    inputs = four_layer_job()
    settings = coupon_settings()
    if defect == 'holes':
        settings.hole_free = False
    elif defect == 'mask':
        settings.bare_board = False
    elif defect == 'drill':
        inputs['hole.xnc'] = ('M48\n; #@! TF.FileFunction,Plated,1,4,PTH\nMETRIC\nT01C0.4\n%\nG90\nG05\n'
                              'T01\nX2.0Y2.0\nM30\n')
    elif defect == 'reference':
        settings.electrical_reference.net = 'missing'
    elif defect == 'wrong-stack':
        settings.stack_preset, settings.material_scenario = 'jlcpcb-2layer-1.6mm', 'd887'
    elif defect == 'no-scenario':
        settings.ClearField('material_scenario')
    elif defect == 'negative-clearance':
        settings.air_below_um = -0.001
    elif defect == 'numeric-seed':
        settings.seeds[0].ClearField('x_um')
    archive = write_job(tmp_path, inputs, archive=True)
    path = tmp_path / 'settings.pb.json'
    path.write_text(MessageToJson(settings), encoding='utf-8')
    with pytest.raises(ImporterError, match=message):
        pex25d.import_file(str(archive), 'kpex:gerber', supporting_files={'settings': str(path)})


@pytest.mark.parametrize('field', ['stack_conflicts', 'exterior', 'layer'])
def test_json_settings_cannot_silently_change_material_or_registration(tmp_path: Path, field: str):
    # A boolean can become PREFER_JOB or OPEN. A fractional layer can round
    # to foil 1 before the integer check. The unmodified coupon imports.
    settings = coupon_settings()
    settings.stack_conflicts = settings.PREFER_PRESET
    text = MessageToJson(settings, preserving_proto_field_name=True)
    before, after = {
        'stack_conflicts': ('"PREFER_PRESET"', 'true'),
        'exterior': ('"OPEN"', 'true'),
        'layer': ('"layer": 1', '"layer": 1.00000000000000001'),
    }[field]
    assert before in text
    path = tmp_path / 'settings.pb.json'
    path.write_text(text.replace(before, after), encoding='utf-8')
    archive = write_job(tmp_path, four_layer_job(), archive=True)
    with pytest.raises(ImporterError, match='Invalid Gerber coupon settings'):
        pex25d.import_file(str(archive), 'gerber', supporting_files={'settings': str(path)})


def test_directory_and_external_stack_with_grounded_walls(tmp_path: Path):
    fab = tmp_path / 'artwork'
    fab.mkdir()
    write_job(fab, four_layer_job())
    settings = coupon_settings()
    settings.ClearField('stack_preset')
    settings.air_below_um = settings.air_above_um = 0
    ref = settings.electrical_reference
    ref.exterior = ref.GROUNDED
    ref.box.lower_left.x = ref.box.lower_left.y = ref.box.lower_left.z = -1_000_000
    ref.box.upper_right.x, ref.box.upper_right.y, ref.box.upper_right.z = 13_000_000, 9_000_000, 3_000_000
    spec, stack = tmp_path / 'request.pb.json', tmp_path / 'stack.pb.json'
    spec.write_text(MessageToJson(settings), encoding='utf-8')
    stack.write_text(MessageToJson(load_board_stackup('JLC04161H-7628', 'fabrication')), encoding='utf-8')
    scene = pex25d.resolve(pex25d.import_file(str(fab), 'gerber', supporting_files={
        'settings': str(spec), 'stack': str(stack)}), strict=True)
    assert scene.electrical_reference == ref
    assert scene.domain.box.lower_left.x == 0
    assert (scene.domain.box.lower_left.z, scene.domain.box.upper_right.z) == (35_000, 1_586_200)


def test_profiled_through_via_and_nonplated_bore_in_physical_solids():
    example = Path(__file__).resolve().parents[2] / 'examples' / 'pcb' / 'via'
    file = pex25d.import_file(str(example / 'artwork'), 'gerber', supporting_files={
        'settings': str(example / 'settings.pb.json')})
    # The published text input must retain the finite dielectric footprint on
    # every ply, including the thin bands between etched inner-layer features.
    scene = pex25d.resolve(pex25d.read_text(pex25d.write_text(file)), strict=True)
    assert scene.electrical_reference.net == 'GND' and not scene.HasField('ground_plane')
    assert {c.net for c in scene.conductors} == {'SIG', 'GND'}
    via_extents = {(l.zlow, l.zhigh) for l in scene.layers if l.connects_below}
    assert via_extents == {(35000, 245400), (260600, 1325600), (1340800, 1551200)}
    assert all(d.HasField('footprint') for d in scene.dielectrics)
    solids = scene_solids(scene, field_margin_um=0)

    def owners(x_um: int, y_um: int, z_um: int) -> Set[str]:
        # A 2 nm-wide interior sample avoids mistaking a face/edge for occupancy.
        x, y = 1000 * x_um, 1000 * y_um
        cell = kdb.Region(kdb.Box(x - 1, y - 1, x + 1, y + 1))
        return {s.name for s in solids.solids for prism in s.prisms if
                prism.zlow < z_um * 1000 < prism.zhigh and not (cell & prism.region).is_empty()}

    # Sample each of four foils and all three dielectric gaps. Probe radius
    # 210 µm is in the 200–225 µm plated annulus, including In1's antipad.
    for z in (10, 100, 250, 600, 1330, 1400, 1570):
        assert owners(650, 650, z) == set(), ('plated bore', z)
        assert owners(1450, 750, z) == set(), ('nonplated bore', z)
        assert owners(1900, 1400, z) == set(), ('profile notch', z)
        assert owners(860, 650, z) == {'SIG'}, ('through barrel', z)
    assert owners(940, 650, 1330) == {'In1.Cu.clearance'}  # between barrel and ground
    assert 'GND' in owners(1100, 650, 1330)  # actual plane beyond the antipad
    assert owners(1560, 750, 600) == {'Core'}  # immediately outside NPTH has no metal wall
    assert owners(940, 650, -100) == owners(940, 650, 1700) == set()


def test_plated_input_requires_thickness_and_npth_only_creates_no_vias(tmp_path: Path):
    example = Path(__file__).resolve().parents[2] / 'examples' / 'pcb' / 'via'
    settings = coupon_settings()
    settings.ClearField('seeds')
    settings.hole_free = False
    spec = tmp_path / 'settings.pb.json'
    spec.write_text(MessageToJson(settings), encoding='utf-8')
    with pytest.raises(ImporterError, match='explicit wall thickness'):
        pex25d.import_file(str(example / 'artwork'), 'gerber', supporting_files={'settings': str(spec)})

    # A registered nonplated-only job needs no wall thickness and must not
    # introduce a conductor through the laminate.
    inputs = four_layer_job()
    inputs['hole.xnc'] = (example / 'artwork' / 'nonplated.xnc').read_text(encoding='ascii')
    archive = write_job(tmp_path, inputs, archive=True)
    settings.seeds.extend(coupon_settings().seeds)
    spec.write_text(MessageToJson(settings), encoding='utf-8')
    file = pex25d.import_file(str(archive), 'gerber', supporting_files={'settings': str(spec)})
    assert not file.vias and all(d.slab.HasField('footprint') for d in file.dielectrics)


def test_internal_profile_cutout_removes_laminate_without_drill_artwork(tmp_path: Path):
    inputs = four_layer_job()
    contour = rectangle(0, 0, 12000000, 8000000) + '\n' + rectangle(9000000, 6000000, 9400000, 6400000)
    inputs['edge.gbr'] = image('Profile,NP', 'D10*\n' + contour, definitions='%ADD10C,0.2*%')
    archive = write_job(tmp_path, inputs, archive=True)
    spec = tmp_path / 'settings.pb.json'
    spec.write_text(MessageToJson(coupon_settings()), encoding='utf-8')
    scene = pex25d.resolve(pex25d.import_file(str(archive), 'gerber', supporting_files={'settings': str(spec)}))
    core, = [s for s in scene_solids(scene, field_margin_um=0).solids if s.name == 'Core']
    section, = core.prisms
    assert (section.region ^ (box(0, 0, 12, 8) - box(9, 6, 9.4, 6.4))).is_empty()


def test_closed_xnc_rout_removes_copper_laminate_and_masks(tmp_path: Path):
    inputs = four_layer_job()
    inputs['top-mask.gbr'] = image('Soldermask,Top', polarity='Negative')
    inputs['bottom-mask.gbr'] = image('Soldermask,Bot', polarity='Negative')
    # The routed opening surrounds an existing cutout at the centre of a pad.
    inside = rectangle(7900000, 3900000, 8100000, 4100000)
    inputs['edge.gbr'] = inputs['edge.gbr'].replace('M02*', inside + '\nM02*')
    path = 'G00X7.5Y3.5\nM15\nG01X8.5Y3.5\nG01X8.5Y4.5\nG01X7.5Y4.5\nG01X7.5Y3.5\nM16'
    inputs['holes.xnc'] = nc('Plated,1,4,PTH', path, diameter='0.2')
    settings = coupon_settings()
    settings.hole_free = settings.bare_board = False
    settings.plating_um = 25
    scene = import_coupon(tmp_path, inputs, settings)
    solids = scene_solids(scene, field_margin_um=0).solids
    # All modeled material must clear the opening, including the island
    # between the profile cutout and the tool's inner edge.
    assert all((prism.region & box(7.5, 3.5, 8.5, 4.5)).is_empty()
               for solid in solids for prism in solid.prisms)
    core, = [s for s in solids if s.name == 'Core']
    section, = core.prisms
    assert (box(8.65, 3.8, 8.7, 4.2) - section.region).is_empty()
    assert (box(8.605, 3.8, 8.62, 4.2) & section.region).is_empty()


def test_two_layer_mask_opening_and_copper_interfaces_in_fastercap_deck(tmp_path: Path):
    pad = 'D10*\nX4000000Y4000000D03*'
    inputs = board(image('Copper,L1,Top', pad), bottom=image('Copper,L2,Bot', pad))
    inputs['top-mask.gbr'] = image('Soldermask,Top', pad, definitions='%ADD10R,1X1*%', polarity='Negative')
    # A positive image on the underside covers only the pad.
    inputs['bottom-mask.gbr'] = image('Soldermask,Bot', pad)
    settings = GerberCouponSettings(stack_preset='jlcpcb-2layer-1.6mm', material_scenario='d887', hole_free=True)
    settings.electrical_reference.exterior = settings.electrical_reference.OPEN
    settings.electrical_reference.net = 'GND'
    settings.seeds.add(net='SIG', layer=1, x_um=4000, y_um=4000)
    settings.seeds.add(net='GND', layer=2, x_um=4000, y_um=4000)
    scene = import_coupon(tmp_path, inputs, settings)
    assert (scene.domain.box.lower_left.z, scene.domain.box.upper_right.z) == (-10000, 1590000)
    assert 'omitted' not in next(m.value for m in scene.metadata if m.key == 'solder_mask')
    # Both pads measure 2 mm x 2 mm. The top window exposes exactly 1 mm².
    paths = pex25d.export(scene, 'fastercap', str(tmp_path / 'deck'), options={'delaunay_b': 0.0})
    summary = exported_surface_summary({p.name: p.read_text(encoding='utf-8')
                                        for p in map(Path, paths) if p.suffix == '.geo'})
    for net, height, area in [('SIG', 1580, 3_000_000), ('GND', 0, 4_000_000)]:
        contact, = [value for name, value in summary.items()
                    if f'_net={net}.geo@z={height},' in name and '_outside=(void)' not in name]
        assert contact == (area,)
    settings.bare_board = True
    bare = import_coupon(tmp_path, inputs, settings)
    assert [d.name for d in bare.dielectrics] == ['Core']
    assert (bare.domain.box.lower_left.z, bare.domain.box.upper_right.z) == (0, 1580000)
    assert 'omitted' in next(m.value for m in bare.metadata if m.key == 'solder_mask')


def test_four_layer_patterned_coating_follows_profile_bores_and_finished_copper(tmp_path: Path):
    example = Path(__file__).resolve().parents[2] / 'examples' / 'pcb' / 'via'
    settings = Parse((example / 'settings.pb.json').read_text(encoding='utf-8'), GerberCouponSettings())
    settings.bare_board = False
    inputs = {name: (example / 'artwork' / name).read_text(encoding='ascii') for name in (
        'B_Cu.gbr', 'F_Cu.gbr', 'In1_Cu.gbr', 'In2_Cu.gbr', 'profile.gbr', 'plated.xnc', 'nonplated.xnc')}
    inputs['top-mask.gbr'] = image('Soldermask,Top', 'D10*\nX650000Y650000D03*',
                                    definitions='%ADD10R,0.72X0.72*%', polarity='Negative')
    inputs['bottom-mask.gbr'] = image('Soldermask,Bot', 'D10*\nX890000Y650000D03*',
                                       definitions='%ADD10R,0.1X0.1*%', polarity='Negative')
    scene = import_coupon(tmp_path, inputs, settings)
    assert (scene.domain.box.lower_left.z, scene.domain.box.upper_right.z) == (-515240, 2086200)
    assert scene.electrical_reference.net == 'GND' and not scene.HasField('ground_plane')
    # The upper opening clears the whole pad, while the lower window intersects
    # its plated annulus. Bores stay open even when they are not mask windows.
    pad = box(0.34, 0.34, 0.96, 0.96)
    profile = box(0, 0, 2, 1.5) - box(1.75, 1.3, 2, 1.5)
    holes = kdb.Region()
    # Circular Gerber apertures have horizontal and vertical chords. The
    # vertices of each 128-gon are half a segment away from those axes.
    angles = [(2*i + 1) * math.pi / 128 for i in range(128)]
    for x, y, radius in ((650000, 650000, 200000), (1450000, 750000, 100000)):
        holes.insert(kdb.Polygon([kdb.Point(x + round(radius * math.cos(a)), y + round(radius * math.sin(a)))
                                  for a in angles]))
    expected = {
        (-15240, 0): pad - holes - box(0.84, 0.6, 0.94, 0.7),
        (4520, 35000): profile - holes - pad,
        (1551200, 1581680): profile - holes - box(0.29, 0.29, 1.01, 1.01),
    }
    mask = mask_sections(scene)
    assert mask.keys() == expected.keys()
    for heights, region in expected.items():
        assert (region ^ mask[heights]).is_empty(), heights
    assert sum((hi - lo) * region.area() for (lo, hi), region in mask.items()) == (
        15240 * expected[-15240, 0].area() +
        30480 * (expected[4520, 35000].area() + expected[1551200, 1581680].area()))


def test_masked_board_needs_both_images(tmp_path: Path):
    settings = coupon_settings()
    settings.bare_board = False
    inputs = four_layer_job()
    inputs['top-mask.gbr'] = image('Soldermask,Top', polarity='Negative')
    with pytest.raises(ImporterError, match='Bot'):
        import_coupon(tmp_path, inputs, settings)


def test_oblique_mask_edge_has_one_shared_grid_intersection_with_copper(tmp_path: Path):
    # A straight mask edge from (4000001, 1000000) to (1000000, 4000000)
    # crosses x=2000000 at y=3000000.33333... nm. The 1 nm grid places
    # the common vertex at y=3000000 in both coating sections.
    inputs = board(image('Copper,L1,Top', 'D10*\nX1000000Y3000000D03*', definitions='%ADD10R,2X6*%'))
    inputs['top-mask.gbr'] = image('Soldermask,Top', 'D10*\nG36*\nX1000000Y1000000D02*\n'
                                    'X4000001Y1000000D01*\nX1000000Y4000000D01*\nX1000000Y1000000D01*\nG37*')
    inputs['bottom-mask.gbr'] = image('Soldermask,Bot')
    settings = GerberCouponSettings(stack_preset='jlcpcb-2layer-1.6mm', material_scenario='d887', hole_free=True)
    settings.electrical_reference.exterior = settings.electrical_reference.OPEN
    settings.seeds.add(net='SIG', layer=1, x_um=1000, y_um=3000)
    scene = import_coupon(tmp_path, inputs, settings)
    expected = {
        (1580000, 1590000): [(1000000, 1000000), (2000000, 1000000), (2000000, 3000000), (1000000, 4000000)],
        (1545000, 1555000): [(2000000, 1000000), (4000001, 1000000), (2000000, 3000000)],
    }
    mask = mask_sections(scene)
    assert mask.keys() == expected.keys()
    for z, points in expected.items():
        target = kdb.Region(kdb.Polygon([kdb.Point(x, y) for x, y in points]))
        assert (mask[z] ^ target).is_empty()


def test_masked_board_rejects_missing_or_unrepresentable_coating_data(tmp_path: Path):
    settings = coupon_settings()
    settings.bare_board = False
    dataset = load_board_stackup(settings.stack_preset, settings.material_scenario)
    settings.ClearField('stack_preset')
    path = tmp_path / 'custom.pb.json'
    inputs = four_layer_job()
    inputs['top-mask.gbr'] = image('Soldermask,Top', polarity='Negative')
    inputs['bottom-mask.gbr'] = image('Soldermask,Bot', polarity='Negative')
    scenario = dataset.process_stack.board_stackup.material_scenarios[0]
    scenario.top_mask.over_copper_um.value = 15.2405  # halfway between two 1 nm planes
    path.write_text(MessageToJson(dataset), encoding='utf-8')
    with pytest.raises(ImporterError, match='cannot be represented'):
        import_coupon(tmp_path, inputs, settings, stack=str(path))
    scenario.ClearField('top_mask')
    path.write_text(MessageToJson(dataset), encoding='utf-8')
    with pytest.raises(ImporterError, match='Soldermask,Top'):
        import_coupon(tmp_path, inputs, settings, stack=str(path))


@pytest.mark.parametrize('preset,scenario,valid_choice', [
    ('unknown', 'd887', 'JLC04161H-7628'), ('jlcpcb-2layer-1.6mm', 'fabrication', 'd887')])
def test_stack_selection_fails_before_opening_artwork(tmp_path: Path, preset: str, scenario: str, valid_choice: str):
    settings = coupon_settings()
    settings.stack_preset, settings.material_scenario = preset, scenario
    spec = tmp_path / 'settings.pb.json'
    spec.write_text(MessageToJson(settings), encoding='utf-8')
    with pytest.raises(ImporterError, match=valid_choice):
        pex25d.import_file(str(tmp_path / 'missing.zip'), 'gerber', supporting_files={'settings': str(spec)})


@pytest.mark.parametrize('height_nm', [34999, 35000, 35001, 50240, 50241])
def test_substituted_coating_height_crosses_foil_and_pad_faces(tmp_path: Path, height_nm: int):
    settings = coupon_settings()
    settings.bare_board = False
    dataset = load_board_stackup(settings.stack_preset, settings.material_scenario)
    settings.ClearField('stack_preset')
    top_mask = dataset.process_stack.board_stackup.material_scenarios[0].top_mask
    top_mask.over_laminate_um.value = height_nm / 1000
    path = tmp_path / 'custom.pb.json'
    path.write_text(MessageToJson(dataset), encoding='utf-8')
    inputs = four_layer_job()
    inputs['top-mask.gbr'] = image('Soldermask,Top', polarity='Negative')
    inputs['bottom-mask.gbr'] = image('Soldermask,Bot', polarity='Positive')
    scene = import_coupon(tmp_path, inputs, settings, stack=str(path))
    # 8 mm² of top copper and 88 mm² of exposed laminate. The separate
    # contributions remain additive when both coatings reach the same height.
    volume = sum((hi - lo) * region.area() for (lo, hi), region in mask_sections(scene).items())
    assert volume == (8 * 15240 + 88 * height_nm) * 10**12
    assert scene.domain.box.upper_right.z == 1551200 + max(50240, height_nm) + 500000


@pytest.mark.parametrize('target', ['member', 'zip', 'settings', 'diagnostics'])
def test_import_never_truncates_linked_inputs(tmp_path: Path, target: str):
    directory = tmp_path / 'source'
    directory.mkdir()
    source = write_job(directory, four_layer_job(), archive=target == 'zip')
    settings = tmp_path / 'settings.pb.json'
    settings.write_text(MessageToJson(coupon_settings()), encoding='utf-8')
    output, diagnostics = tmp_path / 'result.pex25d', tmp_path / 'report.txt'
    original = source if target == 'zip' else directory / 'top.gbr' if target == 'member' else settings
    before = original.read_bytes()
    (diagnostics if target == 'diagnostics' else output).hardlink_to(original)
    code, message = run_cli(Pex25DCLI().main, ['pex25d', 'import', str(source), '--from', 'gerber',
                                              '--supporting', f'settings={settings}', '-o', str(output),
                                              '--out-diagnostics', str(diagnostics)])
    assert original.read_bytes() == before
    assert code == pex25d.ExitCode.USAGE and 'overwrite' in message
    assert not (output if target == 'diagnostics' else diagnostics).exists()


@pytest.mark.parametrize('field', ['plating_um', 'air_above_um', 'x_um'])
def test_boolean_is_not_a_board_dimension(tmp_path: Path, field: str):
    settings, inputs = coupon_settings(), four_layer_job()
    # Numeric one is valid at each location, including the edge pad and
    # a narrow wall. Converting true to 1.0 makes every case look plausible.
    settings.plating_um = settings.air_above_um = settings.seeds[0].x_um = 1
    settings.hole_free = False
    inputs['top.gbr'] = image('Copper,L1,Top', 'D10*\nX1000000Y4000000D03*')
    inputs['hole.xnc'] = 'M48\n; #@! TF.FileFunction,Plated,1,4,PTH\nMETRIC\nT01C0.4\n%\nT01\nX8Y4\nM30\n'
    archive = write_job(tmp_path, inputs, archive=True)
    spec = tmp_path / 'request.pb.json'
    text = MessageToJson(settings, preserving_proto_field_name=True)

    def load(data: str) -> PEX25DScene:
        spec.write_text(data, encoding='utf-8')
        request = pex25d.import_file(str(archive), 'gerber', supporting_files={'settings': str(spec)})
        return pex25d.resolve(request, strict=True)

    assert load(text).conductors
    token = f'"{field}": 1.0'
    assert token in text
    with pytest.raises(ImporterError, match='Invalid Gerber coupon settings'):
        load(text.replace(token, f'"{field}": true'))


def test_quoted_layer_requires_exact_integer(tmp_path: Path):
    job = write_job(tmp_path, four_layer_job(), archive=True)
    text = MessageToJson(coupon_settings())
    path = tmp_path / 'settings.pb.json'
    for value in ('1', '1.00000000000000001'):
        path.write_text(text.replace('"layer": 1', f'"layer": "{value}"'), encoding='utf-8')
        if value == '1':
            assert pex25d.import_file(str(job), 'gerber', supporting_files={'settings': str(path)}).conductors
        else:
            with pytest.raises(ImporterError, match='Invalid Gerber coupon settings'):
                pex25d.import_file(str(job), 'gerber', supporting_files={'settings': str(path)})


@pytest.mark.parametrize('empty', ['top', 'bottom', 'neither'])
def test_clearance_starts_at_occupied_stack_surfaces(tmp_path: Path, empty: str):
    settings, files = coupon_settings(), four_layer_job()
    if empty == 'top':
        files['top.gbr'] = image('Copper,L1,Top')
        del settings.seeds[0]
    if empty != 'bottom':
        files['bottom.gbr'] = image('Copper,L4,Bot', 'D10*\nX4000000Y4000000D03*')
    scene = import_coupon(tmp_path, files, settings)
    prisms = [p for body in scene_solids(scene, field_margin_um=0).solids for p in body.prisms]
    assert min(p.zlow for p in prisms) - scene.domain.box.lower_left.z == 250_000
    assert scene.domain.box.upper_right.z - max(p.zhigh for p in prisms) == 500_000


def test_grounded_box_can_end_at_air_margin_below_empty_foil(tmp_path: Path):
    settings = coupon_settings()
    ref = settings.electrical_reference
    ref.exterior = ref.GROUNDED
    # The first 35 micrometres contain no copper. The first material is
    # the laminate, so the grounded wall may sit 250 micrometres below it.
    ref.box.lower_left.x = ref.box.lower_left.y = -1_000_000
    ref.box.lower_left.z = 35_000 - 250_000
    ref.box.upper_right.x, ref.box.upper_right.y, ref.box.upper_right.z = 13_000_000, 9_000_000, 3_000_000
    scene = import_coupon(tmp_path, four_layer_job(), settings)
    assert scene.domain.box.lower_left.z == ref.box.lower_left.z


def import_args(source: Path, output: Path, report: Path) -> List[str]:
    settings = source.parent / 'settings.pb.json'
    settings.write_text(MessageToJson(coupon_settings()), encoding='utf-8')
    return ['import', str(source), '--from', 'gerber', '--supporting', f'settings={settings}',
            '-o', str(output), '--out-diagnostics', str(report)]


def test_cli_names_broken_fabrication_zip_once(tmp_path: Path):
    source, output = tmp_path / 'broken.zip', tmp_path / 'board.pex25d'
    source.write_bytes(b'PK\x03\x04 not an archive')
    result = run_cli_process('kpex.pex25d', import_args(source, output, tmp_path / 'report.txt'), timeout=30)
    assert result.returncode == pex25d.ExitCode.USAGE, result.stderr
    # Count the diagnostic prefix even if the console wraps the path.
    # The separate command echo has the filename without a colon.
    message = ''.join((result.stdout + result.stderr).split())
    assert message.count(f'{source.name}:') == 1 and 'cannotreadfabricationZIP' in message, result.stderr
    assert not output.exists(), result.stderr


@pytest.mark.parametrize('problem,detail', [
    ('missing', 'cannot read fabrication ZIP'),
    ('member', 'batch/top.gbr:6: unsupported command G92'),
    ('stack', 'Artwork has 2 copper layers'),
    ('reference', 'has no identified copper'),
])
def test_import_names_fabrication_job_once(tmp_path: Path, problem: str, detail: str):
    settings = coupon_settings()
    inputs = four_layer_job()
    if problem == 'member':
        inputs['top.gbr'] = image('Copper,L1,Top', 'G92*')
    elif problem == 'stack':
        inputs = board(image('Copper,L1,Top'))
    elif problem == 'reference':
        settings.electrical_reference.net = 'missing'
    source = tmp_path / 'missing.zip' if problem == 'missing' else write_job(tmp_path, inputs, archive=True)
    spec = tmp_path / 'settings.pb.json'
    spec.write_text(MessageToJson(settings), encoding='utf-8')
    with pytest.raises(ImporterError) as error:
        pex25d.import_file(str(source), 'gerber', supporting_files={'settings': str(spec)})
    message = str(error.value)
    assert message.startswith(f'{source}: ') and message.count(str(source)) == 1
    assert detail in message


def test_import_reports_directory_member_path_once(tmp_path: Path):
    source = tmp_path / 'artwork'
    source.mkdir()
    member = source / 'top.gbr'
    try:
        member.symlink_to(tmp_path / 'outside.gbr')
    except OSError as exc:
        pytest.skip(f'Cannot create a symlink: {exc}')
    settings = tmp_path / 'settings.pb.json'
    settings.write_text(MessageToJson(coupon_settings()), encoding='utf-8')
    with pytest.raises(ImporterError, match='links in a fabrication directory') as error:
        pex25d.import_file(str(source), 'gerber', supporting_files={'settings': str(settings)})
    assert str(member) in str(error.value) and str(error.value).count(str(source)) == 1


@pytest.mark.parametrize('existing', [False, True])
def test_diagnostics_cannot_start_aliasing_a_member_after_mkdir(tmp_path: Path, existing: bool):
    source = tmp_path / 'artwork'
    source.mkdir()
    write_job(source, four_layer_job())
    member = source / 'top.gbr'
    original = member.read_bytes()
    (tmp_path / 'report.txt').hardlink_to(member)
    build = tmp_path / 'build'
    if existing:
        build.mkdir()
    # On POSIX, the diagnostics path first becomes reachable when writing
    # the artifact creates build/. Both spellings refer to the same member.
    artifact = build / 'coupon.pex25d'
    args = import_args(source, artifact, build / '..' / 'report.txt')
    result = run_cli_process('kpex.pex25d', args, timeout=30)
    assert member.read_bytes() == original, result.stderr
    assert result.returncode == pex25d.ExitCode.USAGE, result.stderr
    assert not artifact.exists() and build.exists() == existing


@pytest.mark.parametrize('diagnostics', [False, True])
def test_import_output_link_loop_is_a_usage_error(tmp_path: Path, diagnostics: bool):
    source = write_job(tmp_path, four_layer_job(), archive=True)
    artifact, report = tmp_path / 'coupon.pex25d', tmp_path / 'report.txt'
    link = report if diagnostics else artifact
    try:
        link.symlink_to(link.name)
    except OSError as exc:
        pytest.skip(f'Cannot create a symlink: {exc}')
    result = run_cli_process('kpex.pex25d', import_args(source, artifact, report), timeout=30)
    assert result.returncode == pex25d.ExitCode.USAGE, result.stderr
    error = result.stdout + result.stderr
    assert 'Traceback' not in error and link.name in ''.join(error.split()), error
    assert link.is_symlink() and not (artifact if diagnostics else report).exists()


def test_new_output_directory_does_not_activate_a_dangling_report_link(tmp_path: Path):
    source = tmp_path / 'artwork'
    source.mkdir()
    write_job(source, four_layer_job())
    member = source / 'top.gbr'
    original = member.read_bytes()
    (tmp_path / 'linked.txt').hardlink_to(member)
    build = tmp_path / 'build'
    report = tmp_path / 'report.txt'
    # Here the missing component before '..' is inside a link target,
    # invisible in both CLI arguments. Spelling checks alone cannot catch it.
    try:
        report.symlink_to(Path('build') / '..' / 'linked.txt')
    except OSError as exc:
        pytest.skip(f'Cannot create a symlink: {exc}')
    args = import_args(source, build / 'coupon.pex25d', report)
    result = run_cli_process('kpex.pex25d', args, timeout=30)
    assert member.read_bytes() == original, result.stderr
    assert result.returncode == pex25d.ExitCode.USAGE, result.stderr
    assert not build.exists()

    # Sharing a new output directory is otherwise a legitimate use case.
    args = import_args(source, build / 'coupon.pex25d', build / 'report.txt')
    result = run_cli_process('kpex.pex25d', args, timeout=30)
    assert result.returncode == 0, result.stderr
    assert (build / 'coupon.pex25d').is_file() and (build / 'report.txt').is_file()
