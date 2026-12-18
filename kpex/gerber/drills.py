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

"""Finished through bores from Gerber drill plots and registered XNC/KiCad NC files."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import PurePosixPath
import re
from typing import Dict, Final, Optional, Set, Tuple

import klayout.db as kdb

from kpex.klayout.native_coordinates import is_supported_native_coordinate

from .artwork import BoardArtwork, render_images
from .commands import GerberCoordinates, GerberError, commands, decode_attribute, normalized_artwork
from .inventory import ArtworkFile, is_nc_program


_NUMBER: Final[str] = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)'
_XY: Final[str] = rf'X({_NUMBER})Y({_NUMBER})'


@dataclass
class _NCFormat:
    unit_mm: Optional[Decimal] = None
    digits: Optional[Tuple[int, int]] = None
    zeros: Optional[str] = None
    decimal: bool = False
    declared_unit: Optional[str] = None

    def dimension(self, raw: str, where: str) -> Decimal:
        """Resolve fixed-point Excellon only with an explicit digit/zero convention."""
        value = Decimal(raw)
        if self.unit_mm is None:
            raise GerberError(f'{where}: NC units required')
        if '.' not in raw and not self.decimal and value:
            if self.digits is None:
                raise GerberError(f'{where}: ambiguous fixed-point NC coordinate {raw}; specify its format')
            whole, fraction = self.digits
            digits = raw.lstrip('+-')
            if len(digits) > whole + fraction:
                raise GerberError(f'{where}: NC coordinate exceeds declared format: {raw}')
            if len(digits) < whole + fraction:
                if self.zeros == 'trailing':
                    digits = digits.ljust(whole + fraction, '0')
                elif self.zeros != 'leading':
                    raise GerberError(f'{where}: shortened NC coordinate needs a zero-suppression convention')
            value = Decimal(digits).scaleb(-fraction) * (-1 if raw.startswith('-') else 1)
        coordinate = value * self.unit_mm * 1_000_000
        if not is_supported_native_coordinate(round(coordinate)):
            raise GerberError(f'{where}: NC coordinate outside the artwork grid: {raw}')
        return coordinate

    def format_comment(self, line: str, where: str):
        match = re.fullmatch(r';\s*FORMAT=\{(-|[0-9]):(-|[0-9])\s*/\s*absolute\s*/\s*'
                             r'(metric|inch)\s*/\s*(decimal|suppress leading zeros|'
                             r'suppress trailing zeros|keep zeros)\}', line, re.I)
        if not match:
            raise GerberError(f'{where}: unsupported KiCad coordinate format {line}')
        digits = None if match[1] == '-' or match[2] == '-' else (int(match[1]), int(match[2]))
        notation = match[4].lower()
        if notation != 'decimal' and (not digits or min(digits) < 1):
            raise GerberError(f'{where}: fixed-point NC needs explicit integer/fraction digit counts')
        self.declared_unit = match[3].upper()
        self.digits = digits
        self.decimal = notation == 'decimal'
        self.zeros = {'suppress leading zeros': 'leading', 'suppress trailing zeros': 'trailing'}.get(notation)


def _arc_offsets(start: Tuple[Decimal, Decimal], end: Tuple[Decimal, Decimal],
                 radius: Decimal, clockwise: bool, where: str) -> str:
    # XNC §2.10 limits the chord in source units. Snap the endpoints and
    # centre only after that comparison, particularly for inch semicircles.
    dx, dy = end[0] - start[0], end[1] - start[1]
    chord_squared = dx * dx + dy * dy
    remaining = 4 * radius * radius - chord_squared
    if radius <= 0 or remaining < 0 or tuple(map(round, start)) == tuple(map(round, end)):
        raise GerberError(f'{where}: invalid XNC arc chord or radius')
    factor = (remaining / chord_squared).sqrt() / (-2 if clockwise else 2)
    i = round(start[0] + dx / 2 - dy * factor) - round(start[0])
    j = round(start[1] + dy / 2 + dx * factor) - round(start[1])
    return f'I{i}J{j}'


def nc_image(item: ArtworkFile, *, retain_names: bool = False) -> str:
    """Emit normalized Gerber so bores use the same chord approximation as their pads."""
    output = ['%FSLAX46Y46*%', '%MOMM*%', '%LPD*%', 'G75*']
    fmt = _NCFormat(decimal=PurePosixPath(item.path.lower()).suffix == '.xnc')
    tools: Dict[int, int] = {}
    selected = 0
    phase = 'start'
    route = down = routed = False
    current: Optional[Tuple[Decimal, Decimal]] = None
    names = {a.line for a in item.attributes if (a.command == 'TO' and a.name == '.N') or
             (a.command == 'TD' and a.name in ('', '.N'))} if retain_names else set()
    for number, raw in enumerate(item.text.splitlines(), 1):
        line = raw.strip()
        where = f'{item.path}:{number}'
        if not line:
            continue
        if line.startswith(';'):
            if number in names:
                # Replay XNC object attributes in the same position as the
                # corresponding drill or rout. Never splice in a terminator.
                attribute = line.partition('#@!')[2].strip()
                if '*' in attribute or '%' in attribute:
                    raise GerberError(f'{where}: escape reserved characters in NC net attributes')
                output.append(f'%{attribute}*%')
            if line.upper().startswith('; FORMAT=') or line.upper().startswith(';FORMAT='):
                if phase != 'header' or fmt.declared_unit:
                    raise GerberError(f'{where}: repeated or misplaced coordinate format')
                fmt.format_comment(line, where)
            if re.match(r';\s*(?:backdrill\b|post-machining\b)', line, re.I):
                raise GerberError(f'{where}: partial-depth machining is unsupported')
            if re.match(r';\s*TYPE=(?:PLATED|NON_PLATED)', line, re.I):
                kind = 'Plated' if line.split('=')[1].upper() == 'PLATED' else 'NonPlated'
                if kind != item.function.split(',')[0]:
                    raise GerberError(f'{where}: conflicting tool plating, mixed files are unsupported')
            continue
        if phase == 'start' and line == 'M48':
            phase = 'header'
            continue
        if phase == 'header':
            if line == 'FMAT,2':
                continue
            unit = re.fullmatch(r'(METRIC|INCH)(?:,(LZ|TZ))?', line)
            if unit and fmt.unit_mm is None and (not fmt.declared_unit or fmt.declared_unit == unit[1]):
                fmt.unit_mm = Decimal(1 if unit[1] == 'METRIC' else '25.4')
                if fmt.digits and unit[2] and fmt.zeros:
                    # Excellon LZ/TZ names the retained zeros; KiCad FORMAT describes omitted zeros.
                    if (unit[2] == 'LZ') != (fmt.zeros == 'trailing'):
                        raise GerberError(f'{where}: conflicting zero-suppression declarations')
                continue
            tool = re.fullmatch(rf'T(\d+)C({_NUMBER})', line)
            if tool and fmt.unit_mm is not None:
                tool_id, diameter = int(tool[1]), Decimal(tool[2]) * fmt.unit_mm
                if tool_id <= 0 or tool_id in tools or diameter < Decimal('0.000002'):
                    raise GerberError(f'{where}: invalid or duplicate NC tool {line}')
                aperture = tools[tool_id] = 10 + len(tools)
                output.append(f'%ADD{aperture}C,{diameter:f}*%')
                continue
            if line == '%' and fmt.unit_mm is not None:
                phase = 'body'
                continue
        elif phase == 'body':
            if line == 'M30' and not down:
                phase = 'end'
                continue
            if line == 'G90' or line == ('M71' if fmt.unit_mm == 1 else 'M72'):
                continue
            if line == 'G05' and not down:
                route = False
                continue
            tool = re.fullmatch(r'T(\d+)', line)
            if tool and not down:
                selected = int(tool[1])
                if selected:
                    if selected not in tools:
                        raise GerberError(f'{where}: undefined NC tool {line}')
                    output.append(f'D{tools[selected]}*')
                continue
            # XNC §2.10 allows choosing the tool after positioning a route.
            if not selected and not line.startswith('G00'):
                raise GerberError(f'{where}: select a declared tool before {line}')
            if line == 'M15' and route and not down:
                down = True
                routed = False
                continue
            if line == 'M16' and down:
                if not routed:
                    raise GerberError(f'{where}: empty route between M15 and M16')
                down = False
                continue
            slot = re.fullmatch(_XY + 'G85' + _XY, line)
            if slot and not down:
                x, y, x1, y1 = [fmt.dimension(v, where) for v in slot.groups()]
                output.extend((f'G01X{round(x)}Y{round(y)}D02*', f'X{round(x1)}Y{round(y1)}D01*'))
                current = (x1, y1)
                continue
            move = re.fullmatch(r'(G0[0123])?' + _XY + rf'(?:A({_NUMBER}))?', line)
            if move:
                code = move[1]
                end = (fmt.dimension(move[2], where), fmt.dimension(move[3], where))
                xy = f'X{round(end[0])}Y{round(end[1])}'
                if code is None and not route and not move[4]:
                    output.append(f'{xy}D03*')
                elif code == 'G00' and not down and not move[4]:
                    route = True
                    output.append(f'G01{xy}D02*')
                elif code == 'G01' and down and not move[4]:
                    output.append(f'G01{xy}D01*')
                elif code in ('G02', 'G03') and down and current and move[4]:
                    offsets = _arc_offsets(current, end, fmt.dimension(move[4], where), code == 'G02', where)
                    output.append(f'{code}{xy}{offsets}D01*')
                else:
                    raise GerberError(f'{where}: invalid drill/rout sequence {line}')
                routed = down
                current = end
                continue
        raise GerberError(f'{where}: unsupported NC command or sequence {line}')
    if phase != 'end':
        raise GerberError(f'{item.path}: incomplete NC file, expected M48, units, %, and M30')
    return '\n'.join([*output, 'M02*'])


@dataclass
class _Rout:
    """Track Gerber draws until a move or flash starts a new path."""

    point: Tuple[int, int] = (0, 0)
    operation: int = 2
    linear: bool = True
    visited: Set[Tuple[int, int]] = field(default_factory=set)

    def observe(self, text: str, coordinates: GerberCoordinates, where: str):
        x, y = self.point
        motion = False
        for key, raw in re.findall(r'([GDXYIJ])([+-]?\d+)', text):
            if key == 'G' and int(raw) in (1, 2, 3):
                self.linear = int(raw) == 1
            if key == 'G' and int(raw) in (36, 37):
                raise GerberError(f'{where}: a filled region is not a drill or rout operation')
            if key == 'D' and int(raw) in (1, 2, 3):
                self.operation = int(raw)
            if key in 'XYIJ':
                motion = True
                if key == 'X':
                    x = coordinates.decode(key, raw, where)
                elif key == 'Y':
                    y = coordinates.decode(key, raw, where)
        if self.operation != 1:
            self.visited.clear()
        elif motion and (not self.linear or (x, y) != self.point):
            # A stationary linear draw preserves the current path. With
            # circular interpolation the same endpoints can cut a full circle.
            # Gerber §6.6 permits an open slot. Returning to a previous
            # vertex cuts out an island whose two rims would be plated.
            self.visited.add(self.point)
            if (x, y) in self.visited:
                raise GerberError(f'{where}: closed drill rout, use the board profile for cutouts')
        self.point = (x, y)


def _drill_stream(item: ArtworkFile, count: int) -> str:
    kind, *fields = item.function.split(',')
    hole_type = 'PTH' if kind == 'Plated' else 'NPTH'
    if (len(fields) < 2 or fields[:2] != ['1', str(count)] or
            (len(fields) >= 3 and fields[2] != hole_type) or
            (len(fields) >= 4 and fields[3] not in ('Drill', 'Rout', 'Mixed')) or len(fields) > 4):
        raise GerberError(f'{item.path}: expected declared through span 1,{count},{hole_type}; got {item.function!r}')
    for attr in item.attributes:
        if attr.command == 'TA' and attr.name == '.AperFunction':
            # Gerber drill functions (2026.05, p. 153) also imply plating without
            # an explicit Plated or NonPlated qualifier.
            functions = {decode_attribute(value, f'{item.path}:{attr.line}') for value in attr.values}
            plated = 'Plated' in functions or 'ViaDrill' in functions or {'ComponentDrill', 'PressFit'} <= functions
            bare = 'NonPlated' in functions or ('MechanicalDrill' in functions and
                                                ('Breakout' in functions or 'BreakOut' in functions))
            if (plated and kind != 'Plated') or (bare and kind != 'NonPlated'):
                raise GerberError(f'{item.path}:{attr.line}: conflicting tool plating and file role')
            if {'BackDrill', 'Blind', 'Buried'} & functions:
                raise GerberError(f'{item.path}:{attr.line}: unsupported partial-depth tool {attr.values}')
    if item.polarity != 'Positive':
        raise GerberError(f'{item.path}: drill plot needs positive finished bores')
    if is_nc_program(item.text):
        return nc_image(item)
    coordinates = GerberCoordinates()
    rout = _Rout()
    for cmd in commands(item.text, item.path):
        where = f'{item.path}:{cmd.line}'
        if cmd.extended:
            coordinates.declare(cmd.body, where)
            if cmd.body.startswith('AD'):
                tool = re.fullmatch(r'ADD\d+C,(\d+(?:\.\d*)?|\.\d+)', cmd.body)
                if not tool:
                    raise GerberError(f'{where}: drill/rout requires a plain circular tool')
                if coordinates.scale is None or Decimal(tool[1]) * coordinates.scale < 2:
                    raise GerberError(f'{where}: drill diameter must span at least two artwork grid units')
            if cmd.body.startswith('AB'):
                raise GerberError(f'{where}: aperture blocks are unsupported in drill plots')
            if cmd.body.startswith('LS') and not re.fullmatch(r'LS\+?0*1(?:\.0*)?', cmd.body):
                raise GerberError(f'{where}: drill tool scaling is unsupported, use the finished diameter')
        elif not re.match(r'^G0?4', cmd.body):
            rout.observe(''.join(cmd.body.split()), coordinates, where)
    return normalized_artwork(item.text, item.path, False)


def drill_regions(board: BoardArtwork, drill_free: bool) -> Tuple[kdb.Region, kdb.Region]:
    """Collect plated and nonplated finished bores, both piercing the complete board."""
    files = [item for item in board.files if item.function.split(',')[0] in ('Plated', 'NonPlated')]
    if not files:
        if not drill_free:
            raise GerberError('No drill files; explicitly declare a drill-free board or supply registered drill data')
        return kdb.Region(), kdb.Region()
    layout = render_images([(item.path, _drill_stream(item, len(board.copper))) for item in files], board.dbu_um)
    plated, nonplated = kdb.Region(), kdb.Region()
    for i, item in enumerate(files, 1):
        top = layout.top_cell()
        region = kdb.Region(top.begin_shapes_rec(layout.layer(i, 0))).merged() if top else kdb.Region()
        if not (region - board.profile).is_empty():
            raise GerberError(f'{item.path}: drill falls outside the board profile, check registration')
        (plated if item.function.startswith('Plated,') else nonplated).insert(region)
    if drill_free and not (plated.is_empty() and nonplated.is_empty()):
        raise GerberError('Board declared drill-free contains drill geometry')
    # XNC §2.8 includes closed milling paths. Merge the swept tool areas
    # across all files of each plating class before removing islands:
    # separate slots and overlapping tool ends can also complete a cut.
    plated, nonplated = plated.merged(), nonplated.merged()
    bores = plated | nonplated
    if not bores.holes().is_empty():
        swept = bores
        plated, nonplated = plated.hulls().merged(), nonplated.hulls().merged()
        bores = plated | nonplated

        # The profile may describe a blank around the actual board. If
        # only the enclosed material carries copper after the tool passes,
        # the remaining frame cannot be assumed to be the retained board.
        def retains_copper(removed: kdb.Region) -> bool:
            return any(not (foil - removed).is_empty() for foil in board.copper.values())

        if not retains_copper(bores) and retains_copper(swept):
            raise GerberError('Closed rout encloses all surviving copper, specify the retained board in the profile')
    if (board.profile - bores).merged(True, 0).count() != 1:
        raise GerberError('Drilling must leave one connected board, specify the retained outline in the profile')
    return plated, nonplated
