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

import gzip
import json
from pathlib import Path
import re
from typing import List

from google.protobuf.json_format import Parse
import pytest

from examples.pcb.report_capacitance import main
from kpex import pex25d
from kpex.fastercap.fastercap_error import FasterCapError
from kpex.fastercap.pcb_capacitance import pcb_capacitance
from kpex.fastercap.pex25d_exporter import FasterCapSceneExporter
from kpex.pex25d.electrical import BodyKind, ElectricalBody
from kpex_protobuf.kpex.result.capacitance_matrix_pb2 import MaxwellCapacitanceMatrix
from kpex_protobuf.kpex.pex25d.pex25d_scene_pb2 import PEX25DScene
from tests.common.cli_runner import run_cli_process
from tests.common.fastercap_report import numerical_report
from tests.common.numeric_assertions import approx
from tests.common.pcb_coupon import COUPON, WALLS


def floating_scene() -> PEX25DScene:
    # The reference net deliberately collides with the native enclosure label.
    text = COUPON.replace('GND', 'KPEX_EXTERIOR').replace('EXTERIOR OPEN', f'EXTERIOR {WALLS}')
    text = text.replace('CONDUCTOR A SIG', 'CONDUCTOR A "drive/A"\nCONDUCTOR float FLOATING')
    text += 'BOX CONDUCTOR float LAYER copper LL -25 0 UR -20 100\n'
    return pex25d.resolve(pex25d.read_text(text.encode('utf-8')), strict=True)


def report_for(tmp_path: Path, rows_pf: List[List[float]], names: List[str]) -> Path:
    path = tmp_path / 'report.json'
    # Native FasterCap deck coordinates are µm. 1 pF appears as 1e-6 in its report.
    report = numerical_report([f'g{i}_{s}' for i, s in enumerate(names, 1)],
                              [[v * 1e-6 for v in row] for row in rows_pf], input_file='archive-via.lst')
    path.write_text(json.dumps(report), encoding='utf-8')
    return path


def test_series_floating_capacitors_and_separate_enclosure(tmp_path: Path):
    # Native order F, ref, SIG, enclosure. Two series capacitors (3 and 6 pF)
    # contribute 2 pF in addition to the direct 1 pF SIG-enclosure capacitance.
    names = ['float', 'KPEX_EXTERIOR', 'KPEX_BODY_3', 'KPEX_EXTERIOR_']
    rows = [[9, -6, -3, 0], [-6, 6, 0, 0], [-3, 0, 4, -1], [0, 0, -1, 1]]
    report = report_for(tmp_path, rows, names)
    scene = floating_scene()
    result = pcb_capacitance(scene, report, 'drive/A', expected_input='archive-via.lst')
    assert result.clamped.diagonal_f == approx(4e-12)
    assert result.zero_floating_charge.diagonal_f == approx(3e-12)
    pairs = {p.body: p for p in result.zero_floating_charge.couplings}
    ground = ElectricalBody(BodyKind.NET, 'KPEX_EXTERIOR')
    assert set(pairs) == {ground, None}
    assert pairs[ground].is_finite_reference and not pairs[None].is_finite_reference
    assert pairs[ground].driven_net_to_body_f == approx(2e-12)
    assert pairs[None].driven_net_to_body_f == approx(1e-12)
    assert result.native.conductor_ids == names
    assert result.native.rows[0].values[1] == approx(-6e-12)


def test_asymmetric_charge_directions_survive_schur_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    scene = floating_scene()
    # Row F couples to ref at -4 and SIG at -1; their reverse values differ.
    # After removing F: C_SIG,ref = -2 - (-3)(-4)/8 and C_ref,SIG = -5 - (-6)(-1)/8.
    report = report_for(tmp_path, [[8, -4, -1, 0], [-6, 12, -5, 0], [-3, -2, 9, -1], [0, 0, -2, 3]],
                        ['float', 'KPEX_EXTERIOR', 'KPEX_BODY_3', 'KPEX_EXTERIOR_'])
    scene_path = tmp_path / 'board.pex25d.scene.pb'
    pex25d.write(scene, str(scene_path))
    full = tmp_path / 'raw.pb.json'
    assert main([str(scene_path), str(report), '--net', 'drive/A', '--input-list', 'archive-via.lst',
                 '--native-matrix', str(full)]) == 0
    display = capsys.readouterr().out
    assert "Total capacitance Cii on 'drive/A' = 9 pF" in display
    assert "Total capacitance Cii on 'drive/A' = 8.625 pF" in display
    assert '3.5' in display and '5.75' in display
    restored = Parse(full.read_text(encoding='utf-8'), MaxwellCapacitanceMatrix())
    assert restored.index_convention == restored.EXCITATION_ROWS
    assert restored.rows[1].values[2] == approx(-5e-12)
    result = pcb_capacitance(scene, report, 'drive/A', expected_input='archive-via.lst')
    pair = next(c for c in result.zero_floating_charge.couplings if c.is_finite_reference)
    assert pair.driven_net_to_body_f == approx(3.5e-12)
    assert pair.driven_body_to_net_f == approx(5.75e-12)


@pytest.mark.parametrize('bad,reason', [
    ('singular', 'zero charge'), ('missing', 'lacks conductors'), ('report', 'different solver input'),
    ('unknown', 'Unknown named net'), ('reference', 'fixed reference'), ('finite', 'finite-reference'),
    ('invalid', 'Invalid PCB scene')])
def test_bad_floating_reports(tmp_path: Path, bad: str, reason: str):
    scene = floating_scene()
    names = ['float', 'KPEX_EXTERIOR', 'KPEX_BODY_3', 'KPEX_EXTERIOR_']
    if bad == 'missing':
        names.pop(0)
    rows = [[int(i == j) for j in range(len(names))] for i in range(len(names))]
    if bad == 'singular':
        rows[0][0] = 0
    if bad == 'finite':
        scene.ClearField('electrical_reference')
    if bad == 'invalid':
        scene.electrical_reference.net = 'absent'
    report = report_for(tmp_path, rows, names)
    selected = {'reference': 'KPEX_EXTERIOR', 'unknown': 'missing'}.get(bad, 'drive/A')
    with pytest.raises(FasterCapError, match=reason):
        pcb_capacitance(scene, report, selected, expected_input='wrong.lst' if bad == 'report' else 'archive-via.lst')


def test_open_exterior_no_floating_or_enclosure(tmp_path: Path):
    scene = pex25d.resolve(pex25d.read_text(COUPON.encode('utf-8')), strict=True)
    report = report_for(tmp_path, [[4, -2], [-3, 6]], ['SIG', 'GND'])
    result = pcb_capacitance(scene, report, 'SIG', expected_input='archive-via.lst')
    assert result.zero_floating_charge is None
    assert [p.body for p in result.clamped.couplings] == [ElectricalBody(BodyKind.NET, 'GND')]
    assert result.clamped.couplings[0].is_finite_reference
    assert result.clamped.couplings[0].driven_body_to_net_f == approx(3e-12)


def test_two_mutually_coupled_floating_islands(tmp_path: Path):
    # Three 6 pF capacitors in series, with two independently floating middle nodes.
    text = COUPON.replace('CONDUCTOR A SIG', 'CONDUCTOR A SIG\nCONDUCTOR F1 FLOATING\nCONDUCTOR F2 FLOATING')
    text += 'BOX CONDUCTOR F1 LAYER copper LL -40 0 UR -35 100\nBOX CONDUCTOR F2 LAYER copper LL -25 0 UR -20 100\n'
    scene = pex25d.resolve(pex25d.read_text(text.encode('utf-8')), strict=True)
    report = report_for(tmp_path, [[6, -6, 0, 0], [-6, 12, -6, 0], [0, -6, 12, -6], [0, 0, -6, 6]],
                        ['SIG', 'F1', 'F2', 'GND'])
    result = pcb_capacitance(scene, report, 'SIG', expected_input='archive-via.lst')
    assert result.clamped.diagonal_f == approx(6e-12)
    assert result.zero_floating_charge.diagonal_f == approx(2e-12)
    assert result.zero_floating_charge.couplings[0].driven_net_to_body_f == approx(2e-12)


def test_masked_board_total_capacitance_and_neighbor_with_floating_copper(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    board = Path(__file__).resolve().parents[2] / 'examples' / 'pcb' / 'board'
    source = pex25d.import_file(str(board / 'artwork'), 'gerber', supporting_files={
        'settings': str(board / 'settings.pb.json')})
    scene = pex25d.resolve(pex25d.read_text(pex25d.write_text(source)), strict=True)
    assert {c.net for c in scene.conductors} == {'SIG', 'SENSE', 'GND', 'FLOATING'}
    # Each outer foil has a patterned mask with the published relative permittivity.
    masks = [d for d in scene.dielectrics if d.permittivity == 3.8]
    assert any(d.zlow < 0 for d in masks) and any(d.zhigh > 1_586_200 for d in masks)
    deck = FasterCapSceneExporter().export_deck(scene, output_dir_path=str(tmp_path / 'deck'),
                                                prefix='archive-via', options={'delaunay_b': 0.0})
    assert set(deck.conductor_ids) == {'SIG', 'SENSE', 'GND', 'unnamed-1'}
    # Synthetic network: 2 pF from SIG to SENSE via two series 4 pF
    # capacitors, 1 pF directly, and 5 pF to the finite ground.
    report = report_for(tmp_path, [[8, -4, 0, -4], [-4, 5, 0, -1], [0, 0, 5, -5], [-4, -1, -5, 10]],
                        ['unnamed-1', 'SENSE', 'GND', 'SIG'])
    result = pcb_capacitance(scene, report, 'SIG', expected_input='archive-via.lst')
    assert result.native.conductor_ids == ['unnamed-1', 'SENSE', 'GND', 'SIG']
    assert result.clamped.diagonal_f == approx(10e-12)
    assert result.zero_floating_charge.diagonal_f == approx(8e-12)
    pairs = {p.body.name: p for p in result.zero_floating_charge.couplings}
    assert set(pairs) == {'GND', 'SENSE'}
    assert pairs['GND'].is_finite_reference and not pairs['SENSE'].is_finite_reference
    assert pairs['GND'].driven_net_to_body_f == approx(5e-12)
    assert pairs['SENSE'].driven_net_to_body_f == approx(3e-12)
    path = tmp_path / 'archive-via.pex25d.scene.pb'
    pex25d.write(scene, str(path))
    assert main([str(path), str(report), '--net', 'SIG']) == 0
    clamped, reduced = capsys.readouterr().out.split('Named-terminal response')
    assert "floating-body 'unnamed-1'" in clamped and 'floating-body' not in reduced
    assert "Cii on 'SIG' = 8 pF" in reduced and "net 'GND' (finite reference)" in reduced


def test_reciprocity_discrepancy_is_visible_without_repairing_native_data(tmp_path: Path,
                                                                        capsys: pytest.CaptureFixture[str]):
    scene = pex25d.resolve(pex25d.read_text(COUPON.encode('utf-8')), strict=True)
    path = tmp_path / 'archive-via.pex25d.scene.pb'
    pex25d.write(scene, str(path))
    report = report_for(tmp_path, [[4, -2], [-3, 6]], ['SIG', 'GND'])
    assert main([str(path), str(report), '--net', 'SIG']) == 0
    output = capsys.readouterr().out
    assert 'Reciprocity' in output
    assert "net 'GND' (finite reference) 2 3 40%" in ' '.join(output.split())


@pytest.mark.parametrize('drive,ground,labels', [('SIG', 'GND', ['SIG', 'GND']),
                                                  ('信号', '接地', ['KPEX_BODY_1', 'KPEX_BODY_2'])])
def test_redirected_couplings_keep_names_and_both_directions(
        tmp_path: Path, drive: str, ground: str, labels: List[str]):
    # A redirected Windows console can fail at the heading after the raw
    # matrix was saved. Non-ASCII names must also survive the same pipe.
    source = COUPON.replace('SIG', f'"{drive}"').replace('GND', f'"{ground}"')
    scene = pex25d.resolve(pex25d.read_text(source.encode('utf-8')), strict=True)
    path = tmp_path / 'archive-via.pex25d.scene.pb'
    pex25d.write(scene, str(path))
    report = report_for(tmp_path, [[4, -2], [-3, 6]], labels)
    raw = tmp_path / 'raw.pb.json'
    result = run_cli_process('examples.pcb.report_capacitance',
                             [str(path), str(report), '--net', drive, '--native-matrix', str(raw)],
                             env={'PYTHONIOENCODING': 'cp1252'}, timeout=30)
    assert result.returncode == 0, result.stderr
    assert f"Cii on '{drive}' = 4 pF" in result.stdout
    assert f"net '{ground}' (finite reference) 2 3 40%" in ' '.join(result.stdout.split())
    assert Parse(raw.read_text(encoding='utf-8'), MaxwellCapacitanceMatrix()).conductor_ids == labels


@pytest.mark.parametrize('truncated', [True, False])
def test_damaged_compressed_scene_reports_path_without_matrix(
        tmp_path: Path, truncated: bool, capsys: pytest.CaptureFixture[str]):
    scene = pex25d.resolve(pex25d.read_text(COUPON.encode('utf-8')), strict=True)
    path = tmp_path / 'archive-via.pex25d.scene.pb.gz'
    data = gzip.compress(scene.SerializeToString())
    # A missing trailer and an invalid deflate block fail in different readers.
    path.write_bytes(data[:-3] if truncated else data[:10] + bytes([255]) * 35)
    report = report_for(tmp_path, [[4, -2], [-3, 6]], ['SIG', 'GND'])
    raw = tmp_path / 'raw.pb.json'
    assert main([str(path), str(report), '--net', 'SIG', '--native-matrix', str(raw)]) == 2
    output = capsys.readouterr()
    assert str(path) in output.err and 'Traceback' not in output.err
    assert not output.out and not raw.exists()


@pytest.mark.parametrize('example', ['board', 'via'])
def test_board_solver_instructions_resolve_locally(example: str):
    directory = Path(__file__).resolve().parents[2] / 'examples' / 'pcb' / example
    page = (directory / 'README.md').read_text(encoding='utf-8')
    match = re.search(r'\[solver resource controls\]\(([^)#]+)#([^)]+)\)', page)
    assert match
    target = (directory / match[1]).read_text(encoding='utf-8')
    assert match[2] in {h.lower().replace(' ', '-') for h in re.findall(r'^## (.+)$', target, re.M)}
    assert '5 GiB' in target and 'swap' in target
