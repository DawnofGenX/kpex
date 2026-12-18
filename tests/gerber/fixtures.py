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

from pathlib import Path
from typing import Dict, Optional
import zipfile

import klayout.db as kdb


def image(function: str, drawing: str = '', *, definitions: str = '%ADD10R,2X2*%',
          polarity: str = 'Positive', units: str = 'MM') -> str:
    return '\n'.join(('%FSLAX46Y46*%', f'%MO{units}*%', f'%TF.FileFunction,{function}*%',
                      f'%TF.FilePolarity,{polarity}*%', definitions, drawing, 'M02*'))


def nc(function: str, moves: str, *, units: str = 'METRIC', header: str = '', diameter: str = '0.5') -> str:
    return f'M48\n; #@! TF.FileFunction,{function}\n{header}{units}\nT01C{diameter}\n%\nG90\nG05\nT01\n{moves}\nM30\n'


def rectangle(left: int, bottom: int, right: int, top: int) -> str:
    return (f'X{left}Y{bottom}D02*\nX{right}Y{bottom}D01*\nX{right}Y{top}D01*\n'
            f'X{left}Y{top}D01*\nX{left}Y{bottom}D01*')


def board(top: str, *, bottom: Optional[str] = None) -> Dict[str, str]:
    return {'top.gbr': top, 'bottom.gbr': bottom or image('Copper,L2,Bot'),
            'edge.gbr': image('Profile,NP', 'D10*\n' + rectangle(0, 0, 12000000, 8000000),
                              definitions='%ADD10C,0.2*%')}


def write_job(root: Path, inputs: Dict[str, str], archive: bool = False) -> Path:
    if archive:
        dest = root / 'board.zip'
        with zipfile.ZipFile(dest, 'w') as stream:
            for name, value in inputs.items():
                stream.writestr('batch/' + name, value.encode('utf-8'))
        return dest
    for name, value in inputs.items():
        (root / name).write_bytes(value.encode('utf-8'))
    return root


def box(x0: float, y0: float, x1: float, y1: float) -> kdb.Region:
    """Independent expected grid coordinates from millimetres."""
    return kdb.Region(kdb.Box(*(round(value * 1_000_000) for value in (x0, y0, x1, y1))))


def upstream_fixture(dialect: str, restore: bool = False) -> str:
    def attribute(value: str) -> str:
        if dialect == 'native':
            return '%' + value + '*%'
        if dialect == 'comment':
            return 'G04 #@! ' + value + '*'
        return ''
    sequence = ['%LPD*%', attribute('TO.N,A'), 'D10*', 'X4000000Y4000000D03*', attribute('TD'),
                attribute('TO.N,B'), 'D10*', 'X8000000Y4000000D03*', attribute('TD'), '%LPC*%',
                'D11*', 'X4000000Y4000000D03*']
    if restore:
        sequence.extend(('%LPD*%', 'D12*', 'X4000000Y4000000D03*'))
    return image('Copper,L1,Top', '\n'.join(sequence),
                 definitions='%ADD10R,2X2*%\n%ADD11R,1X1*%\n%ADD12R,0.5X0.5*%')
