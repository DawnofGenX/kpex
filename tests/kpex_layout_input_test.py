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

"""
--layout of 'kpex extract' and 'kpex pex25d': a layout that KLayout reads, for LVS, or a Gerber fabrication job,
which 'kpex pex25d' imports with its board stack instead of a PDK
"""

import json
from pathlib import Path
from typing import List, Optional, Tuple
import zipfile

import allure
from google.protobuf.json_format import MessageToJson
import pytest

from kpex import pex25d
from kpex.kpex_cli import KpexCLI
from kpex.pcb_stackup import load_board_stackup
from kpex.pex25d.diagnostics import ExitCode
from kpex.util.protobuf_json import parse_protobuf_json
from kpex_protobuf.kpex.gerber.coupon_import_pb2 import GerberCouponSettings
from kpex_protobuf.kpex.pex25d.pex25d_file_pb2 import PEX25DFile
from tests.common.cli_runner import REPO_DIR, run_cli, run_result
from tests.common.pdk_test_config import PDKName, PDKTestConfig

BOARD = Path(REPO_DIR) / 'examples' / 'pcb' / 'board'
ARTWORK = BOARD / 'artwork'
SETTINGS = BOARD / 'settings.pb.json'  # NOTE: selects the four-layer stack and its fabrication scenario
FOUR_LAYER = 'JLC04161H-7628'
NFET_GDS_PATH = PDKTestConfig(PDKName.SKY130A).gds_path('test_patterns', 'nfet_li1.gds.gz')
# Starts as a ZIP archive does, so it is a Gerber fabrication job, but reading it as one fails
BROKEN_JOB = b'PK\x03\x04 not an archive'


def zipped(directory: Path, archive: Path) -> Path:
    with zipfile.ZipFile(archive, 'w') as stream:
        for member in sorted(directory.iterdir()):
            stream.write(member, member.name)
    return archive


def settings_selecting(tmp_path: Path, stack_preset: str, material_scenario: str) -> Path:
    """
    :return: the settings of the example board, but with this stack selection, empty for none
    """
    settings = parse_protobuf_json(SETTINGS.read_text(encoding='utf-8'), GerberCouponSettings())
    settings.stack_preset, settings.material_scenario = stack_preset, material_scenario
    path = tmp_path / 'settings.pb.json'
    path.write_text(MessageToJson(settings), encoding='utf-8')
    return path


def kpex_pex25d(tmp_path: Path, *arguments: str) -> Tuple[int, str]:
    code, output = run_cli(KpexCLI().main, ['kpex', 'pex25d', '--out-dir', str(tmp_path / 'out'), *arguments])
    return code, ' '.join(output.split())  # NOTE: the console wraps the messages


def without_settings_digest(file: PEX25DFile) -> PEX25DFile:
    stripped = PEX25DFile()
    stripped.CopyFrom(file)
    entries = [entry for entry in stripped.metadata if entry.key != 'gerber_settings_sha256']
    del stripped.metadata[:]
    stripped.metadata.extend(entries)
    return stripped


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Gerber", "PEX25D")
@pytest.mark.parametrize('environment_pdk', [None, 'sky130A'], ids=['no-pdk', 'environment-pdk'])
@pytest.mark.parametrize('archive', [True, False], ids=['zip', 'directory'])
def test_gerber_job_is_imported_as_pex25d_import_does_without_a_pdk(archive: bool, environment_pdk: Optional[str],
                                                                     tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # NOTE: the default PDK of the environment, e.g. of IIC-OSIC-TOOLS, is no --pdk given for the board
    monkeypatch.delenv('PDK', raising=False)
    if environment_pdk is not None:
        monkeypatch.setenv('PDK', environment_pdk)
    job = zipped(ARTWORK, tmp_path / 'board.zip') if archive else ARTWORK
    out_file = tmp_path / 'board.pex25d.pb'
    code, output = kpex_pex25d(tmp_path, '--layout', str(job), '--gerber-settings', str(SETTINGS),
                               '--out-file', str(out_file))
    assert code == ExitCode.OK, output
    expected = pex25d.import_file(str(job), 'gerber', supporting_files={'settings': str(SETTINGS)})
    assert pex25d.read(str(out_file)) == expected
    result = run_result(tmp_path / 'out' / job.name.removesuffix('.zip'))
    assert (result['pdk'], result['cell'], result['stage'], result['exit_code']) == (None, None, 'done', 0)
    assert result['inputs'] == {'layout': str(job), 'lvsdb': None, 'schematic': None,
                                'gerber_settings': str(SETTINGS)}
    assert [(f['kind'], f['path']) for f in result['files'] if f['kind'] != 'log'] == \
           [('pex25d_file', str(out_file))]


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Gerber", "PEX25D")
@pytest.mark.parametrize('stack_options', [
    ['--board-stack', FOUR_LAYER, '--board-material-scenario', 'fabrication'],
    # NOTE: a stack of one material scenario needs none given
    ['--board-stack', 'stack.pb.json'],
], ids=['packaged', 'file-of-one-scenario'])
def test_board_stack_option_selects_the_stack_as_the_settings_do(stack_options: List[str], tmp_path: Path):
    job = zipped(ARTWORK, tmp_path / 'board.zip')
    (tmp_path / 'stack.pb.json').write_text(MessageToJson(load_board_stackup(FOUR_LAYER, 'fabrication')),
                                            encoding='utf-8')
    by_settings, by_option = tmp_path / 'settings.pex25d.pb', tmp_path / 'option.pex25d.pb'
    code, output = kpex_pex25d(tmp_path, '--layout', str(job), '--gerber-settings', str(SETTINGS),
                               '--out-file', str(by_settings))
    assert code == ExitCode.OK, output
    stack_options = [str(tmp_path / option) if option.endswith('.json') else option for option in stack_options]
    code, output = kpex_pex25d(tmp_path, '--layout', str(job), '--gerber-settings',
                               str(settings_selecting(tmp_path, '', '')), *stack_options,
                               '--out-file', str(by_option))
    assert code == ExitCode.OK, output
    board_stack_file = [option for option in stack_options if option.endswith('.json')]
    assert run_result(tmp_path / 'out' / 'board')['inputs'].get('board_stack') == next(iter(board_stack_file), None)
    # NOTE: the settings differ in their stack selection only, of which the file records the digest
    assert without_settings_digest(pex25d.read(str(by_option))) == \
           without_settings_digest(pex25d.read(str(by_settings)))


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Gerber", "PEX25D")
@pytest.mark.parametrize('stack_options, settings_selection, message', [
    # One place selects the stack: the command line or the settings, also by the material scenario alone
    (['--board-stack', FOUR_LAYER], (FOUR_LAYER, 'fabrication'),
     f"--board-stack {FOUR_LAYER} and the stack_preset and material_scenario of --gerber-settings"),
    (['--board-stack', FOUR_LAYER, '--board-material-scenario', 'fabrication'], ('', 'fabrication'),
     "and the material_scenario of --gerber-settings"),
    # Neither: the stack is never taken from the job, which only states its finished thickness
    ([], ('', ''), f"Select the board stack with --board-stack, or with the stack_preset of --gerber-settings"),
    ([], ('', 'fabrication'), "Select the board stack with --board-stack"),
    (['--board-stack', FOUR_LAYER], ('', ''),
     f"--board-stack {FOUR_LAYER}: Board stack {FOUR_LAYER} has several material scenarios, "
     f"select one: d887, fabrication"),
    (['--board-stack', FOUR_LAYER, '--board-material-scenario', 'nominal'], ('', ''),
     "Unknown material scenario 'nominal'; available: d887, fabrication"),
    (['--board-stack', 'JLC04161H'], ('', ''), f"Unknown board stack 'JLC04161H'; available:"),
    ([], ('JLC04161H', ''), f"Unknown board stack 'JLC04161H'; available:"),
], ids=['both', 'scenario-in-settings', 'neither', 'scenario-alone', 'several-scenarios', 'unknown-scenario',
        'unknown-stack', 'unknown-stack-in-settings'])
def test_board_stack_is_selected_once_before_the_artwork_is_read(stack_options: List[str],
                                                                 settings_selection: Tuple[str, str],
                                                                 message: str, tmp_path: Path):
    job = tmp_path / 'board.zip'
    job.write_bytes(BROKEN_JOB)
    out_result = tmp_path / 'result.json'
    code, output = kpex_pex25d(tmp_path, '--layout', str(job), '--out-result', str(out_result),
                               '--gerber-settings', str(settings_selecting(tmp_path, *settings_selection)),
                               *stack_options, '--out-file', str(tmp_path / 'board.pex25d'))
    assert code == ExitCode.DIAGNOSTIC_ERRORS, output
    assert message in output
    assert 'cannot read fabrication ZIP' not in output
    if message.startswith('Unknown board stack'):
        assert FOUR_LAYER in output.split(message)[-1]
    assert json.loads(out_result.read_text(encoding='utf-8'))['stage'] == 'arguments'


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Gerber", "PEX25D")
@pytest.mark.parametrize('problem, detail', [
    # The reader names the job itself, the importer adds it to the other errors of the job (#900)
    ('broken', 'cannot read fabrication ZIP'),
    ('reference', "Finite reference net 'missing' has no identified copper"),
])
def test_gerber_job_that_cannot_be_imported_is_an_error_of_its_stage(problem: str, detail: str, tmp_path: Path):
    job = tmp_path / 'board.zip'
    settings = SETTINGS
    if problem == 'broken':
        job.write_bytes(BROKEN_JOB)
    else:
        zipped(ARTWORK, job)
        settings = settings_selecting(tmp_path, FOUR_LAYER, 'fabrication')
        selected = parse_protobuf_json(settings.read_text(encoding='utf-8'), GerberCouponSettings())
        selected.electrical_reference.net = 'missing'
        settings.write_text(MessageToJson(selected), encoding='utf-8')
    code, output = kpex_pex25d(tmp_path, '--layout', str(job), '--gerber-settings', str(settings),
                               '--out-file', str(tmp_path / 'board.pex25d'))
    assert code == ExitCode.DIAGNOSTIC_ERRORS, output
    result = run_result(tmp_path / 'out' / 'board')
    message, = [e for e in result['errors'] if e.startswith('Could not import the Gerber fabrication job: ')]
    assert message.startswith(f'Could not import the Gerber fabrication job: {job}: ') and detail in message
    assert message.count(str(job)) == 1, message
    assert result['stage'] == 'pex25d'
    assert not (tmp_path / 'board.pex25d').exists()


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Gerber", "PEX25D")
@pytest.mark.parametrize('option', [
    ['--pdk', 'sky130A'], ['--corner', 'nominal'], ['--tech-catalog', 'catalog.pb.json'],
    ['--lvsdb', 'board.lvsdb.gz'], ['--cell', 'TOP'],
    # NOTE: the defaults of these, given, still ask for what LVS and a PDK give
    ['--port-labels', 'auto'], ['--blackbox', 'n'], ['--diel', 'all'],
    ['--cache-lvs', 'n'], ['--cache-dir', 'cache'], ['--lvs-verbose', 'y'],
    ['--grid', '0.001'], ['--domain-margin', '10'], ['--with-source-refs', 'y'],
], ids=lambda option: option[0])
def test_gerber_job_rejects_the_options_of_layouts_for_lvs(option: List[str], tmp_path: Path):
    code, output = kpex_pex25d(tmp_path, '--layout', str(ARTWORK), '--gerber-settings', str(SETTINGS), *option,
                               '--out-file', str(tmp_path / 'board.pex25d'))
    assert code == ExitCode.USAGE, output
    assert f"--layout {ARTWORK} is a Gerber fabrication job, not for the options of layouts for LVS: " \
           f"{option[0]}" in output


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Gerber")
@pytest.mark.parametrize('arguments, message', [
    (['pex25d', '--layout', str(ARTWORK)], f"--layout {ARTWORK} is a Gerber fabrication job, which needs "
                                           f"--gerber-settings"),
    (['pex25d', '--layout', str(ARTWORK), '--gerber-settings', str(SETTINGS), '--board-material-scenario', 'd887'],
     "--board-material-scenario is a material scenario of --board-stack, which is not given"),
    (['pex25d', '--pdk', 'sky130A', '--layout', NFET_GDS_PATH, '--board-stack', FOUR_LAYER],
     f"--board-stack: only for a Gerber fabrication job as --layout, not for --layout {NFET_GDS_PATH}"),
    (['pex25d', '--pdk', 'sky130A', '--lvsdb', 'nfet.lvsdb.gz', '--gerber-settings', str(SETTINGS),
      '--board-stack', FOUR_LAYER], "--gerber-settings, --board-stack: only for a Gerber fabrication job as --layout"),
    (['extract', '--layout', str(ARTWORK), '--fastercap'],
     f"--layout {ARTWORK} is a Gerber fabrication job, which 'kpex pex25d' reads, 'kpex extract' needs a layout "
     f"for LVS"),
    # NOTE: the deprecated form without subcommand is an extraction
    (['--gds', str(ARTWORK), '--2.5D'], "which 'kpex pex25d' reads, 'kpex extract' needs a layout for LVS"),
], ids=['no-settings', 'scenario-without-stack', 'board-options-of-layout', 'board-options-of-lvsdb',
        'extract', 'without-subcommand'])
def test_options_that_need_the_other_kind_of_layout_are_usage_errors(arguments: List[str], message: str,
                                                                    tmp_path: Path):
    code, output = run_cli(KpexCLI().main, ['kpex', *arguments, '--out-dir', str(tmp_path)])
    assert code == ExitCode.USAGE, output
    assert message in ' '.join(output.split())


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "Gerber", "PEX25D")
@pytest.mark.parametrize('pdk_source', ['none', 'environment', 'option'])
def test_layout_that_cannot_be_read_is_an_error_whatever_the_pdk(pdk_source: str, tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch):
    # NOTE: a layout that can't be read is of no known kind, which decides whether the run needs a PDK:
    #       without one, the run must not resolve a technology, with one, it is no LVS input either
    monkeypatch.delenv('PDK', raising=False)
    if pdk_source == 'environment':
        monkeypatch.setenv('PDK', 'sky130A')
    missing, out_file, out_result = tmp_path / 'board.zip', tmp_path / 'board.pex25d', tmp_path / 'result.json'
    code, output = kpex_pex25d(tmp_path, *(['--pdk', 'sky130A'] if pdk_source == 'option' else []),
                               '--layout', str(missing), '--gerber-settings', str(SETTINGS),
                               '--out-result', str(out_result), '--out-file', str(out_file))
    assert code == ExitCode.DIAGNOSTIC_ERRORS, output
    message = f"Can't read layout file at path {missing}"
    assert message in output
    assert message in json.loads(out_result.read_text(encoding='utf-8'))['errors']
    assert not out_file.exists()


@allure.parent_suite("Unit Tests")
@allure.tag("CLI", "PEX25D")
@pytest.mark.parametrize('layout', [['--layout', NFET_GDS_PATH], []], ids=['layout', 'none'])
def test_pex25d_of_a_layout_for_lvs_still_needs_a_pdk(layout: List[str], tmp_path: Path,
                                                      monkeypatch: pytest.MonkeyPatch):
    # NOTE: only a Gerber fabrication job is read without a PDK, which the parser no longer requires itself
    monkeypatch.delenv('PDK', raising=False)
    code, output = kpex_pex25d(tmp_path, *layout, '--out-file', str(tmp_path / 'nfet.pex25d'))
    assert code == ExitCode.USAGE, output
    assert "the following arguments are required: --pdk" in output


@allure.parent_suite("Unit Tests")
@allure.tag("CLI")
@pytest.mark.parametrize('name, content, message', [
    # A single Gerber file is no fabrication job, which has its drills, outline and stack
    ('F_Cu.gbr', (ARTWORK / 'F_Cu.gbr').read_bytes(), "unknown layout format. kpex reads layouts that KLayout reads "
     "(GDS2, OASIS, CIF, DXF, LStream; LEF/DEF and MAG by suffix) and Gerber fabrication jobs (a ZIP or directory "
     "of Gerber X2/RS-274X and Excellon files)"),
    # One byte short of the signature of a ZIP archive
    ('board.zip', b'PK\x03', "unknown layout format"),
    ('truncated.gds', b'\x00\x06\x00\x02\x02\x58', "KLayout can't read it: Unexpected end-of-file"),
], ids=['gerber-file', 'short-zip-signature', 'truncated-gds'])
def test_layout_that_klayout_cannot_read_is_an_error_naming_the_layout(name: str, content: bytes, message: str,
                                                                       tmp_path: Path):
    layout = tmp_path / name
    layout.write_bytes(content)
    out_result = tmp_path / 'result.json'
    code, output = kpex_pex25d(tmp_path, '--pdk', 'sky130A', '--layout', str(layout), '--out-result', str(out_result),
                               '--out-file', str(tmp_path / 'layout.pex25d'))
    assert code == ExitCode.DIAGNOSTIC_ERRORS, output
    assert f"--layout {layout}: {message}" in output
    assert json.loads(out_result.read_text(encoding='utf-8'))['inputs']['layout'] == str(layout)
