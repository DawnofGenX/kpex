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

"""PCB line examples: check the actual copper, spacing and the independent holdout."""

import json
import os
from pathlib import Path
import shlex
import shutil
import sys
from typing import List, Tuple

from google.protobuf.json_format import MessageToJson
import klayout.db as kdb
import pytest

from examples.pcb.microstrip import make_coupon, summarize
from kpex import pex25d
from kpex.fastercap.pex25d_exporter import FasterCapSceneExporter
from kpex.plugin_api.v1 import region_of
from kpex_protobuf.kpex.result.capacitance_matrix_pb2 import (
    ElectrostaticBoundaryConditions as Boundary, MaxwellCapacitanceMatrix as Matrix,
)
from tests.common.fastercap_report import numerical_report
from tests.common.pcb_coupon import native_interfaces


@pytest.mark.parametrize('arguments,stem,width,depth,gap', [
    (['--layers', '2'], 'microstrip-2', 300, 1510, 0),
    (['--layers', '2', '--comparison-depth'], 'microstrip-2-depth1600', 300, 1600, 0),
    (['--layers', '4'], 'microstrip-4', 200, 210.4, 0),
    (['--layers', '2', '--gap-um', '300'], 'coplanar-300', 250, 1510, 300),
    (['--layers', '2', '--gap-um', '350', '--comparison-depth'], 'coplanar-350-depth1600', 250, 1600, 350),
])
def test_bare_gerber_coupon(arguments: List[str], stem: str, width: int, depth: float, gap: int,
                           tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / 'case'
    monkeypatch.setattr(sys, 'argv', ['make_coupon', str(root), *arguments, '--grounded-box'])
    make_coupon.main()
    path = root / f'{stem}-box-10mm.pex25d.scene.pb'
    scene = pex25d.read(str(path))
    assert set(c.net for c in scene.conductors) == {'SIG', 'GND'}
    assert scene.electrical_reference.net == 'GND' and not scene.HasField('ground_plane')
    assert all(s.permittivity == 4.5 for s in scene.dielectrics)
    assert scene.units.grid_numerator == 1 and scene.units.grid_denominator == 1000
    walls = scene.electrical_reference.box
    assert (walls.upper_right.x - walls.lower_left.x, walls.upper_right.z - walls.lower_left.z) == (
        12_000_000, 8_000_000)
    # The four-layer coupon leaves the bottom foil empty. Its underside
    # is the laminate surface, 35 um above the nominal foil datum.
    assert scene.domain.box.lower_left.z == (35_000 if depth == 210.4 else 0) - 500_000
    layers = {layer.name: layer for layer in scene.layers}
    plane = 'In1.Cu' if depth == 210.4 else 'B.Cu'
    assert layers['F.Cu'].zlow - layers[plane].zhigh == round(depth * 1000)
    regions = {(c.net, r.layer): region_of(r) for c in scene.conductors for r in c.regions}
    signal = regions['SIG', 'F.Cu']
    sig = signal.bbox()
    assert (sig.width(), sig.height(), sig.bottom) == (width * 1000, 10_000_000, 1_000_000)
    assert regions['GND', plane].bbox() == kdb.Box(0, 0, 10_000_000, 12_000_000)
    if gap:
        # Probe away from the two fixed return vias at the near end.
        strip = kdb.Region(kdb.Box(0, 5999000, 10000000, 6001000))
        left, right = sorted((p.bbox() for p in (regions['GND', 'F.Cu'] & strip).each()), key=lambda b: b.left)
        assert sig.left - left.right == right.left - sig.right == gap * 1000
        assert left.width() == right.width() == 3_000_000
        assert regions['GND', 'barrel.L1-L2'].count() == 2
    else:
        assert set(regions) == {('SIG', 'F.Cu'), ('GND', plane)}
    for region in regions.values():
        b = region.bbox()
        assert walls.lower_left.x < b.left < b.right < walls.upper_right.x
        assert walls.lower_left.y < b.bottom < b.top < walls.upper_right.y


def test_coplanar_air_has_no_laminate_or_lower_plane(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / 'air'
    monkeypatch.setattr(sys, 'argv', ['make_coupon', str(root), '--air', '--length-mm', '20'])
    make_coupon.main()
    scene = pex25d.read(str(root / 'coplanar-air-open-20mm.pex25d.scene.pb'))
    assert scene.electrical_reference.exterior == scene.electrical_reference.OPEN
    assert scene.background.permittivity == 1 and not scene.dielectrics and not scene.HasField('ground_plane')
    metal, = scene.layers
    assert metal.zhigh - metal.zlow == 6250
    boxes = sorted((region_of(r).bbox() for c in scene.conductors for r in c.regions), key=lambda b: b.left)
    left, signal, right = boxes
    assert (left.width(), signal.width(), right.width()) == (3_000_000, 250_000, 3_000_000)
    assert signal.left - left.right == right.left - signal.right == 250_000
    assert signal.height() == 20_000_000
    deck = FasterCapSceneExporter().export_deck(scene, output_dir_path=str(root / 'deck'),
                                                prefix='coplanar-air-open-20mm', options={'delaunay_b': 0.0})
    assert set(deck.conductor_ids) == {'SIG', 'GND'}
    assert native_interfaces(deck, '(void)', 'SIG')[:6] == (4875, 1000, 0, 5125, 21000, 6.25)
    assert native_interfaces(deck, '(void)', 'GND')[:6] == (1625, 0, 0, 8375, 22000, 6.25)


@pytest.mark.parametrize('arguments', [
    ['--air', '--length-mm', '0'], ['--layers', '2', '--gap-um', '301'],
    ['--layers', '4', '--comparison-depth'], ['--air', '--gap-um', '300'],
])
def test_incompatible_line_options_leave_no_artwork(arguments: List[str], tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / 'unused'
    monkeypatch.setattr(sys, 'argv', ['make_coupon', str(root), *arguments])
    with pytest.raises(SystemExit) as failure:
        make_coupon.main()
    assert failure.value.code == 2 and not root.exists()


@pytest.mark.parametrize('grounded,limit', [(False, 2145), (True, 2139)])
def test_extreme_lengths_include_all_clearances(grounded: bool, limit: int, tmp_path: Path,
                                               monkeypatch: pytest.MonkeyPatch):
    # The native coordinate range applies to the full span, including the
    # shell outside the specified inner wall. No mesh is needed to test it.
    for length in (limit - 1, limit, limit + 1):
        output = tmp_path / str(length)
        args = ['make_coupon', str(output), '--air', '--length-mm', str(length)]
        if grounded:
            args.append('--grounded-box')
        monkeypatch.setattr(sys, 'argv', args)
        if length <= limit:
            make_coupon.main()
            assert output.exists()
        else:
            with pytest.raises(SystemExit) as failure:
                make_coupon.main()
            assert failure.value.code == 2 and not output.exists()


def air_reports(root: Path, slope_pf_m: float) -> List[str]:
    root.mkdir()
    reports = []
    for length in (10, 20, 30, 40):
        # Native report gives unit-voltage excitation rows in µm geometry units,
        # so each fF of capacitance is represented by 1e-9 in FasterCap.
        value = (slope_pf_m * length + 12 + (3 if length == 30 else 0)) * 1e-9
        data = numerical_report(['g2_GND', 'g1_SIG'], [[value * 2, -value * 0.6], [-value * 0.8, value]],
                                input_file=f'coplanar-air-open-{length}mm.lst')
        path = root / f'{length}.json'
        path.write_text(json.dumps(data), encoding='utf-8')
        reports.append(str(path))
    return reports


def test_line_fit_help_identifies_slope(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as exit_status:
        summarize.main(['--help'])
    assert exit_status.value.code == 0
    assert 'capacitance per unit length' in ' '.join(capsys.readouterr().out.split())


def test_open_air_capacitance_fit_keeps_holdout_and_signs_separate(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    fine, coarse = air_reports(tmp_path / 'fine', 22.65), air_reports(tmp_path / 'coarse', 20)
    assert summarize.main(['--air', *fine, '--coarse', *coarse, '--residual-budget-ff', '2']) == 0
    output = capsys.readouterr().out
    assert 'C[SIG;SIG],22.6500,12.0000,694.5000,691.5000,-3.0000' in output
    assert '-C[SIG;GND],18.1200' in output and '-C[GND;SIG],13.5900' in output
    assert 'held_out_residual_exceeds_declared_budget' in output
    assert 'Refinement change = 11.70% (target 1%)' in output
    assert 'Open thin-strip limit = 22.65' in output
    assert 'closed_box' not in output and 'KPEX_EXTERIOR' not in output


def test_bad_unselected_diagonal_cannot_suggest_convergence(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    fine, coarse = air_reports(tmp_path / 'fine', 22.65), air_reports(tmp_path / 'coarse', 22.60)
    # A sign error on GND can leave the fitted SIG capacitance unchanged.
    path = Path(coarse[0])
    data = json.loads(path.read_text(encoding='utf-8'))
    data['iterations'][0]['matrix']['real'][0][0] = -1e-6
    path.write_text(json.dumps(data), encoding='utf-8')
    assert summarize.main(['--air', *fine, '--coarse', *coarse, '--residual-budget-ff', '10']) == 2
    error = capsys.readouterr()
    assert 'GND' in error.err and 'sign' in error.err and not error.out


def test_mixed_length_reports_fail_before_printing_a_fit(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    reports = air_reports(tmp_path / 'reports', 22.65)
    reports[2], reports[3] = reports[3], reports[2]
    assert summarize.main(['--air', *reports, '--residual-budget-ff', '10']) == 2
    output = capsys.readouterr()
    assert 'different solver input' in output.err and not output.out


def grounded_reports(tmp_path: Path) -> Tuple[List[str], Path, Matrix]:
    fastercap, palace = [], []
    for length in (10, 20, 30, 40):
        stem = f'microstrip-4-box-{length}mm'
        # Three excitations for the explicitly meshed shell. The finite-box
        # model has two terminals and an implicit wall held at zero potential.
        value = (50 * length + 8) * 1e-9
        report = numerical_report(['g1_SIG', 'g2_KPEX_EXTERIOR', 'g3_GND'],
                                  [[value, -0.2 * value, -0.8 * value], [-0.2 * value, value, -0.8 * value],
                                   [-0.8 * value, -0.8 * value, 2 * value]], input_file=f'{stem}.lst')
        path = tmp_path / f'{stem}.json'
        path.write_text(json.dumps(report), encoding='utf-8')
        fastercap.append(str(path))
        matrix = Matrix(unit=Matrix.FARAD, conductor_ids=['GND', 'SIG'], conductor_selection=Matrix.ALL_CONDUCTORS,
                        index_convention=Matrix.CHARGE_ROWS)
        matrix.boundary_conditions.outer_boundary = Boundary.GROUND
        matrix.rows.add(values=[2 * value * 1e-6, -0.8 * value * 1e-6])
        matrix.rows.add(values=[-0.8 * value * 1e-6, (49 * length + 8) * 1e-15])
        path = tmp_path / f'{stem}.pb.json'
        path.write_text(MessageToJson(matrix), encoding='utf-8')
        palace.append(str(path))
    arguments = ['--layers', '4', '--grounded-box', *fastercap, '--palace', *palace, '--residual-budget-ff', '1']
    return arguments, path, matrix


def test_grounded_engine_comparison_requires_matching_boundary(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    arguments, path, matrix = grounded_reports(tmp_path)
    assert summarize.main(arguments) == 0
    output = capsys.readouterr().out
    assert 'Palace C[SIG;SIG],49.0000' in output
    assert 'Engine difference = 2.02% of mean slope (target 3%)' in output
    assert 'closed_box_charge_sum_pct_of_signal_charge' in output
    assert 'Open thin-strip' not in output
    # true can be coerced to enum number 1, incorrectly certifying
    # the units as farads before the two slopes are compared.
    path.write_text(MessageToJson(matrix).replace('"FARAD"', 'true'), encoding='utf-8')
    assert summarize.main(arguments) == 2
    error = capsys.readouterr()
    assert 'unit' in error.err.lower() and not error.out
    matrix.boundary_conditions.outer_boundary = Boundary.ZERO_NORMAL_FLUX
    path.write_text(MessageToJson(matrix), encoding='utf-8')
    assert summarize.main(arguments) == 2
    error = capsys.readouterr()
    assert 'grounded exterior' in error.err and not error.out
    matrix.boundary_conditions.outer_boundary = Boundary.GROUND
    matrix.rows[1].values[0] = 1e-16
    path.write_text(MessageToJson(matrix), encoding='utf-8')
    assert summarize.main(arguments) == 2
    error = capsys.readouterr()
    assert 'sign' in error.err and 'SIG' in error.err and not error.out


@pytest.mark.parametrize('column,token', [(0, True), (1, False)])
def test_comparison_rejects_boolean_matrix_entries(
        tmp_path: Path, capsys: pytest.CaptureFixture[str], column: int, token: bool):
    # Both values would have legal signs if coerced to 1 F and 0 F. Neither
    # affects the fitted signal diagonal, so a plausible fit can still appear.
    arguments, path, matrix = grounded_reports(tmp_path)
    data = json.loads(MessageToJson(matrix))
    data['rows'][0]['values'][column] = token
    path.write_text(json.dumps(data), encoding='utf-8')
    assert summarize.main(arguments) == 2
    error = capsys.readouterr()
    assert error.err and not error.out


@pytest.mark.parametrize('preserve_metadata', [False, True], ids=['copy', 'same-size-and-time'])
def test_refinement_needs_distinct_reports_at_every_length(
        tmp_path: Path, capsys: pytest.CaptureFixture[str], preserve_metadata: bool):
    fine, coarse = air_reports(tmp_path / 'fine', 22.65), air_reports(tmp_path / 'coarse', 22.25)
    if preserve_metadata:
        # A replacement can keep both size and timestamp. JSON whitespace
        # makes the file sizes equal regardless of float formatting.
        reports = (Path(fine[-1]), Path(coarse[-1]))
        size = max(path.stat().st_size for path in reports)
        for path in reports:
            path.write_bytes(path.read_bytes().ljust(size))
            os.utime(path, (1_700_000_000, 1_700_000_000))
    args = ['--air', *fine, '--coarse', *coarse, '--residual-budget-ff', '10']
    assert summarize.main(args) == 0
    assert 'Refinement change = 1.77%' in capsys.readouterr().out
    # Copying only the longest report would bring the change below 1%.
    copy = shutil.copy2 if preserve_metadata else shutil.copyfile
    copy(fine[-1], coarse[-1])
    assert summarize.main(args) == 2
    error = capsys.readouterr()
    assert '40' in error.err and not error.out


def test_missing_coarse_report_returns_usage_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    fine, coarse = air_reports(tmp_path / 'fine', 22.65), air_reports(tmp_path / 'coarse', 22.25)
    Path(coarse[-1]).unlink()
    assert summarize.main(['--air', *fine, '--coarse', *coarse, '--residual-budget-ff', '10']) == 2
    error = capsys.readouterr()
    assert '40.json' in error.err and not error.out


def test_distinct_reports_can_have_equal_slopes(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    fine, coarse = air_reports(tmp_path / 'fine', 22.65), air_reports(tmp_path / 'coarse', 22.65)
    for path in map(Path, coarse):
        report = json.loads(path.read_text(encoding='utf-8'))
        report['iterations'][0]['matrix']['real'][0][0] *= 1.01
        path.write_text(json.dumps(report), encoding='utf-8')
    assert summarize.main(['--air', *fine, '--coarse', *coarse, '--residual-budget-ff', '10']) == 0
    assert 'Refinement change = 0.00%' in capsys.readouterr().out


def test_native_matrix_example_uses_standalone_prepared_paths():
    # The preparation loop is a subshell. Its local variables are gone.
    guide = Path(make_coupon.__file__).with_name('README.md').read_text(encoding='utf-8')
    command, = [line for line in guide.split('`') if line.startswith('python -m examples.pcb.report_capacitance ')]
    assert shlex.split(command)[3:] == ['run10/microstrip-4-box-10mm.pex25d.scene.pb', 'run10/fine/report.json',
                                         '--net', 'SIG', '--native-matrix', 'run10/native.pb.json']
