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

from __future__ import annotations

import json
from pathlib import Path
import zipfile

import klayout.db as kdb
import pytest

from kpex.gerber import FileMapping, GerberError, read_artwork
from kpex.gerber.commands import normalized_artwork
from tests.common.cli_runner import run_python_script
from tests.gerber.fixtures import board, box, image, rectangle, upstream_fixture, write_job


@pytest.mark.parametrize('dialect', ['native', 'comment', 'plain'])
@pytest.mark.parametrize('restore', [False, True])
def test_clearance_across_attribute_changes(tmp_path: Path, dialect: str, restore: bool):
    source = upstream_fixture(dialect, restore)
    result = read_artwork(write_job(tmp_path, board(source)))
    expected = box(3, 3, 5, 5) + box(7, 3, 9, 5) - box(3.5, 3.5, 4.5, 4.5)
    restored = box(3.75, 3.75, 4.25, 4.25)
    if restore:
        expected += restored
    copper = result.copper[1]
    # The original failure left a full copper pad where the 1 mm² clearance was drawn.
    assert copper.area() == (7_250_000_000_000 if restore else 7_000_000_000_000)
    assert (copper ^ expected).is_empty()
    assert (copper & box(3.51, 3.51, 3.70, 3.70)).is_empty()
    assert (copper & restored).is_empty() == (not restore)
    top = next(item for item in result.files if item.path == 'top.gbr')
    events = [event for event in top.attributes if event.command in ('TD', 'TO')]
    assert [(e.command, e.name, e.values) for e in events] == (
        [] if dialect == 'plain' else [('TO', '.N', ('A',)), ('TD', '', ()),
                                       ('TO', '.N', ('B',)), ('TD', '', ())])
    for event in events:
        assert top.text[event.offset:].startswith(('%TO', '%TD', 'G04 #@!'))


def test_profiles_negative_plane_and_mask_share_registration(tmp_path: Path):
    # A nonzero profile pen and an asymmetric hole distinguish centerline and mirroring errors.
    clear = 'D10*\nX8000000Y4000000D03*'
    data = board(image('Copper,L1,Top', clear), bottom=image('Copper,L4,Bot', clear))
    data['inner2.gbr'] = image('Copper,L2,Inr', clear, polarity='Negative')
    data['inner3.gbr'] = image('Copper,L3,Inr')
    data['edge.gbr'] = image('Profile,NP', 'D10*\n' + rectangle(0, 0, 12000000, 8000000)
                             + '\n' + rectangle(1000000, 1000000, 2000000, 2000000),
                             definitions='%ADD10C,0.75*%')
    data['mask.gbr'] = image('Soldermask,Bot', clear, polarity='Negative')
    data['PTH.drl'] = 'M48\n; #@! TF.FileFunction,Plated,1,4,PTH\nMETRIC\nT01C0.5\n%\nM30\n'
    data['job.gbrjob'] = json.dumps({'GeneralSpecs': {'LayerNumber': 4}, 'FilesAttributes': [
        {'Path': 'mask.gbr', 'FileFunction': 'SolderMask,Bot', 'FilePolarity': 'Negative'},
        {'Path': 'drawing.pdf', 'FileFunction': 'FabricationDrawing'}]})
    data['drawing.pdf'] = '%PDF-1.4\n%%EOF'
    data['notes.pdf'] = '%PDF-1.6\n%%EOF'
    data['legend.GTO'] = image('Legend,Top')
    result = read_artwork(write_job(tmp_path, data, archive=True))
    outline = box(0, 0, 12, 8) - box(1, 1, 2, 2)
    pad = box(7, 3, 9, 5)
    assert (result.profile ^ outline).is_empty()
    assert (result.copper[1] ^ pad).is_empty()
    assert (result.copper[4] ^ pad).is_empty()
    assert (result.copper[2] ^ (outline - pad)).is_empty()
    assert (result.masks['Bot'] ^ (outline - pad)).is_empty()
    assert result.copper[3].is_empty()
    assert ('batch/PTH.drl', 'Plated,1,4,PTH') in [(f.path, f.function) for f in result.files]
    assert result.ignored_files == ('batch/drawing.pdf', 'batch/legend.GTO', 'batch/notes.pdf')
    assert result.job.path == 'batch/job.gbrjob'
    assert result.job.data == data['job.gbrjob'].encode('utf-8')


def test_units_macros_and_step_repeat(tmp_path: Path):
    # Rectangle macro primitive dimensions in caller units. Two repeats remain distinct.
    drawing_mm = '%SRX2Y1I2.54J0*%\nD10*\nX2540000Y2540000D03*\n%SR*%'
    drawing_in = '%SRX2Y1I0.1J0*%\nD10*\nX100000Y100000D03*\n%SR*%'
    top = image('Copper,L1,Top', drawing_mm, definitions='%AMREC*21,1,$1,$2,0,0,0*%\n%ADD10REC,1.27X0.508*%')
    bot = image('Copper,L2,Bot', drawing_in, definitions='%AMREC*21,1,$1,$2,0,0,0*%\n%ADD10REC,0.05X0.02*%',
                units='IN')
    result = read_artwork(write_job(tmp_path, board(top, bottom=bot)))
    expected = box(1.905, 2.286, 3.175, 2.794) + box(4.445, 2.286, 5.715, 2.794)
    assert (result.copper[1] ^ expected).is_empty()
    assert (result.copper[2] ^ expected).is_empty()


def test_arcs_regions_and_thermal_spokes(tmp_path: Path):
    # Right-hand semicircle of radius 2 mm. Point tests are far from the tessellated curve.
    region = 'G75*\nD10*\nG36*\nX4000000Y2000000D02*\nG03X4000000Y6000000I0J2000000D01*\nG01X4000000Y2000000D01*\nG37*'
    # Clear horizontal stripe across the half disk, restore a narrow vertical bridge.
    drawing = region + '\n%LPC*%\nD11*\nX5000000Y4000000D03*\n%LPD*%\nD12*\nX5000000Y4000000D03*'
    result = read_artwork(write_job(tmp_path, board(image('Copper,L1,Top', drawing,
        definitions='%ADD10C,0.1*%\n%ADD11R,8X0.5*%\n%ADD12R,0.4X0.7*%'))))
    region = result.copper[1]
    for occupied in (box(4.3, 4.7, 5.2, 5), box(4.9, 3.8, 5.1, 4.2)):
        assert (occupied - region).is_empty()
    for void in (box(4.3, 3.9, 4.6, 4.1), box(2.5, 2.5, 3.5, 3.5)):
        assert (void & region).is_empty()
    assert region.count() == 1


def test_mapping_and_unattributed_files(tmp_path: Path):
    art = image('Copper,L1,Top', 'D10*\nX4000000Y4000000D03*')
    data = board(art)
    data['renamed.ger'] = data.pop('top.gbr').replace('%TF.FileFunction,Copper,L1,Top*%', '')
    data['bottom.gbl'] = data.pop('bottom.gbr').replace('%TF.FileFunction,Copper,L2,Bot*%', '')
    write_job(tmp_path, data)
    with pytest.raises(GerberError, match='renamed.ger: ambiguous'):
        read_artwork(tmp_path)
    imported = read_artwork(tmp_path, mappings={'renamed.ger': FileMapping('Copper,L1,Top')})
    assert (imported.copper[1] ^ box(3, 3, 5, 5)).is_empty()


@pytest.mark.parametrize('change, expected', [
    ('%IFprivate.gbr*%', r'top.gbr:\d+: unsupported extended command IF'),
    ('G92*', r'top.gbr:\d+: unsupported command G92'),
    ('%AMTEST*99,1,1*%', r'top.gbr:\d+: unsupported macro primitive 99'),
])
def test_command_diagnostics(tmp_path: Path, change: str, expected: str):
    data = board(image('Copper,L1,Top', change))
    with pytest.raises(GerberError, match=expected):
        read_artwork(write_job(tmp_path, data))


@pytest.mark.parametrize('problem, message', [
    ('count', 'four copper'), ('duplicates', 'duplicate Copper'), ('profile', 'Missing board profile'),
    ('open', 'open or branching'), ('face', 'order/face'), ('coordinates', 'SameCoordinates conflicts'),
    ('polarity', 'conflicting file polarity'), ('function', 'conflicting FileFunction'),
    ('missing-file', 'missing member'), ('jobs', 'Multiple fabrication jobs'),
    ('array', 'single board'), ('profiles', 'disjoint profiles'),
])
def test_inventory_diagnostics(tmp_path: Path, problem: str, message: str):
    data = board(image('Copper,L1,Top'))
    if problem == 'count':
        del data['bottom.gbr']
    elif problem == 'duplicates':
        data['bottom.gbr'] = data['top.gbr']
    elif problem == 'profile':
        del data['edge.gbr']
    elif problem == 'open':
        data['edge.gbr'] = data['edge.gbr'].replace('X0Y0D01*', '')
    elif problem == 'face':
        data['bottom.gbr'] = data['bottom.gbr'].replace('L2,Bot', 'L2,Top')
    elif problem == 'coordinates':
        for name, origin in [('top.gbr', 'Original'), ('bottom.gbr', 'Aux')]:
            data[name] = f'%TF.SameCoordinates,{origin}*%\n' + data[name]
    elif problem in ('polarity', 'function', 'missing-file'):
        data['board.gbrjob'] = json.dumps({'FilesAttributes': [{
            'Path': 'absent' if problem == 'missing-file' else 'top.gbr',
            'FileFunction': 'Profile' if problem == 'function' else 'Copper,L1,Top',
            'FilePolarity': 'Negative' if problem == 'polarity' else 'Positive'}]})
    elif problem == 'array':
        data['top.gbr'] = '%TF.Part,Array*%\n' + data['top.gbr']
    elif problem == 'profiles':
        data['edge.gbr'] = data['edge.gbr'].replace('M02*', rectangle(14000000, 0, 18000000, 4000000) + '\nM02*')
    elif problem == 'jobs':
        data.update({'one.gbrjob': '{}', 'two.gbrjob': '{}'})
    with pytest.raises(GerberError, match=message):
        read_artwork(write_job(tmp_path, data))


def test_overlapping_repeats_composite_complete_blocks_in_order(tmp_path: Path):
    # The clear feature in the first copy lies at the center of the next dark pad.
    drawing = ('D10*\n%SRX2Y1I2J0*%\n%LPD*%\nX4000000Y4000000D03*\n'
               '%LPC*%\nD11*\nX6000000Y4000000D03*\n%SR*%')
    top = image('Copper,L1,Top', drawing, definitions='%ADD10R,2X2*%\n%ADD11R,1X1*%')
    copper = read_artwork(write_job(tmp_path, board(top))).copper[1]
    assert (copper ^ box(3, 3, 7, 5)).is_empty()


def test_disjoint_copper_reports_registration_error(tmp_path: Path):
    top = image('Copper,L1,Top', 'D10*\nX99000000Y99000000D03*')
    write_job(tmp_path, board(top))
    with pytest.raises(GerberError, match='top.gbr: image is disjoint'):
        read_artwork(tmp_path)


def test_arc_stroke_profile_has_closed_quantized_chords(tmp_path: Path):
    outline = ('G75*\nD10*\nX0Y0D02*\nX8000000Y0D01*\nG03X8000000Y8000000I0J4000000D01*\n'
               'G01X0Y8000000D01*\nX0Y0D01*')
    data = board(image('Copper,L1,Top'))
    data['edge.gbr'] = image('Profile,NP', outline, definitions='%ADD10C,0.2*%')
    profile = read_artwork(write_job(tmp_path, data)).profile
    assert (box(9, 3, 11, 5) - profile).is_empty()
    assert (box(11.9, 0, 12, 0.1) & profile).is_empty()
    assert profile.bbox() == kdb.Box(0, 0, 12000000, 8000000)


def test_metadata_does_not_load_geometry_or_protobuf():
    check = run_python_script("""
from kpex.gerber import FileMapping
from kpex.gerber.inventory import parse_job
import sys
assert parse_job(b'{"GeneralSpecs":{"LayerNumber":2}}')['GeneralSpecs']['LayerNumber'] == 2
assert not {'klayout', 'kpex_protobuf'} & sys.modules.keys()
""")
    assert check.returncode == 0, check.stderr


@pytest.mark.parametrize('bad_name', ['../foreign', '/foreign', 'D:/foreign', 'a//foreign', 'a/../b'])
def test_zip_requires_unique_archive_relative_names(tmp_path: Path, bad_name: str):
    archive = write_job(tmp_path, board(image('Copper,L1,Top')), archive=True)
    with zipfile.ZipFile(archive, 'a') as z:
        z.writestr(bad_name, b'')
    with pytest.raises(GerberError, match='invalid ZIP member'):
        read_artwork(archive)


def test_archive_rejects_link_instead_of_silently_omitting_drill(tmp_path: Path):
    archive = write_job(tmp_path, board(image('Copper,L1,Top')), archive=True)
    link = zipfile.ZipInfo('batch/holes')
    link.create_system = 3
    link.external_attr = 0o120777 << 16
    with zipfile.ZipFile(archive, 'a') as z:
        z.writestr(link, b'../private')
    with pytest.raises(GerberError, match='invalid ZIP member'):
        read_artwork(archive)


def test_duplicate_zip_member_cannot_replace_board_outline(tmp_path: Path):
    archive = write_job(tmp_path, board(image('Copper,L1,Top')), archive=True)
    with zipfile.ZipFile(archive, 'a') as z, pytest.warns(UserWarning, match='Duplicate'):
        z.writestr('batch/edge.gbr', b'')
    with pytest.raises(GerberError, match='duplicate'):
        read_artwork(archive)


def test_job_with_duplicate_layer_number_is_ambiguous(tmp_path: Path):
    data = board(image('Copper,L1,Top'))
    data['board.gbrjob'] = '{"GeneralSpecs":{"LayerNumber":4,"LayerNumber":2}}'
    with pytest.raises(GerberError, match='board.gbrjob: .*duplicate.*LayerNumber'):
        read_artwork(write_job(tmp_path, data))


def test_file_role_mapping_cannot_silently_omit_a_layer(tmp_path: Path):
    data = board(image('Copper,L1,Top'))
    data['drill.ger'] = image('Plated,1,2,PTH').replace('%TF.FileFunction,Plated,1,2,PTH*%', '')
    with pytest.raises(GerberError, match='drill.ger: .*FileFunction'):
        read_artwork(write_job(tmp_path, data), mappings={'drill.ger': FileMapping('Platde,1,2,PTH')})


def test_edge_plating_needs_a_conductor_model(tmp_path: Path):
    data = board(image('Copper,L1,Top'))
    data['edge.gbr'] = data['edge.gbr'].replace('Profile,NP', 'Profile,P')
    with pytest.raises(GerberError, match='edge.gbr: .*edge plating'):
        read_artwork(write_job(tmp_path, data))


@pytest.mark.parametrize('archive', [False, True])
def test_package_limits_cover_the_entire_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archive: bool):
    # Keep the archive tiny while checking both sides of each inclusive limit.
    data = board(image('Copper,L1,Top'))
    path = write_job(tmp_path, data, archive=archive)
    size = (sum(len(text.encode('utf-8')) for text in data.values()) if archive else
            sum((path / name).stat().st_size for name in data))
    monkeypatch.setattr('kpex.gerber.inventory._MAX_UNPACKED_BYTES', size)
    monkeypatch.setattr('kpex.gerber.inventory._MAX_MEMBERS', len(data))
    assert set(read_artwork(path).copper) == {1, 2}
    monkeypatch.setattr('kpex.gerber.inventory._MAX_UNPACKED_BYTES', size - 1)
    with pytest.raises(GerberError, match='uncompressed bytes'):
        read_artwork(path)
    monkeypatch.setattr('kpex.gerber.inventory._MAX_UNPACKED_BYTES', size + 1)
    monkeypatch.setattr('kpex.gerber.inventory._MAX_MEMBERS', len(data) - 1)
    with pytest.raises(GerberError, match='members'):
        read_artwork(path)


def test_repeat_limit_includes_successive_blocks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # Both blocks fit individually. Their combined six flashes must count together.
    repeat = '%SRX3Y1I3J0*%\nX2000000Y{}D03*\n%SR*%'
    data = board(image('Copper,L1,Top', 'D10*\n' + repeat.format(2000000) + '\n' + repeat.format(5000000)))
    path = write_job(tmp_path, data)
    monkeypatch.setattr('kpex.gerber.commands._MAX_REPEAT_COMMANDS', 6)
    assert read_artwork(path).copper[1].count() == 6
    monkeypatch.setattr('kpex.gerber.commands._MAX_REPEAT_COMMANDS', 5)
    with pytest.raises(GerberError, match=r'top.gbr:\d+: step-and-repeat exceeds 5'):
        read_artwork(path)


@pytest.mark.parametrize('x', [-2147483648, -2147483647, 2147483646, 2147483647])
def test_preflight_excludes_unsafe_native_endpoints(x: int):
    # The adjacent interior points remain usable. Avoid handing exact native
    # endpoints to a geometry operation even on regressions (KLayout #2552).
    drawing = image('Copper,L1,Top', f'D10*\nX{x}Y1D03*')
    if x in (-2147483648, 2147483647):
        with pytest.raises(GerberError, match=r'top.gbr:\d+: .*outside the supported artwork grid'):
            normalized_artwork(drawing, 'top.gbr', False)
    else:
        assert f'X{x}Y1D03*' in normalized_artwork(drawing, 'top.gbr', False)


def test_inch_coordinate_exceeds_grid_even_when_it_fits_the_format(tmp_path: Path):
    # 85 in is 2159 mm. Checking just the raw digits misses native overflow.
    top = image('Copper,L1,Top', 'D10*\nX85000000Y1D03*', units='IN')
    with pytest.raises(GerberError, match=r'top.gbr:\d+: X85000000 outside the supported artwork grid'):
        read_artwork(write_job(tmp_path, board(top)))
