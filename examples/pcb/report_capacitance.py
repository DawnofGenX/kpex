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

"""Report one named net's total capacitance and both directions of each FasterCap coupling in pF."""

import argparse
from pathlib import Path
import sys
import zlib
from typing import Optional, Sequence

from google.protobuf.json_format import MessageToJson

from kpex.fastercap.fastercap_error import FasterCapError
from kpex.fastercap.pcb_capacitance import NetCapacitance, pcb_capacitance, reciprocity_error
from kpex.pex25d import read
from kpex.pex25d.artifact import ArtifactFormat, ArtifactKind, derive_path
from kpex.plugin_api.v1 import ExportError
from kpex.util.stdio import use_utf8_stdio


def print_capacitance(title: str, values: NetCapacitance, net: str):
    print(f'\n{title}')
    print(f'  Total capacitance Cii on {net!r} = {values.diagonal_f * 1e12:.9g} pF')
    print(f'  {"Body":32} {"-Q(body)/V(net) [pF]":>23} {"-Q(net)/V(body) [pF]":>23} {"Reciprocity":>13}')
    for pair in values.couplings:
        body = pair.body
        label = f'{body.kind.value} {body.name!r}' if body else 'grounded enclosure'
        if pair.is_finite_reference:
            label += ' (finite reference)'
        error = reciprocity_error(pair.driven_net_to_body_f, pair.driven_body_to_net_f)
        discrepancy = f'{100 * error:.4g}%' if error is not None else 'n/a'
        print(f'  {label:32} {pair.driven_net_to_body_f * 1e12:23.9g}'
              f' {pair.driven_body_to_net_f * 1e12:23.9g} {discrepancy:>13}')


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', type=Path, help='resolved finite-reference PEX25D scene')
    parser.add_argument('report', type=Path, help='completed FasterCap numerical report')
    parser.add_argument('--net', required=True, help='electrical net name in the scene')
    parser.add_argument('--input-list', help='exact input filename recorded by FasterCap, defaults to <scene stem>.lst')
    parser.add_argument('--native-matrix', type=Path, metavar='PATH', help='write the complete native matrix in '
                        'farads as MaxwellCapacitanceMatrix protobuf JSON to a new file')
    args = parser.parse_args(argv)
    try:
        try:
            scene = read(str(args.scene), kind=ArtifactKind.SCENE)
        except (EOFError, zlib.error, OSError) as exc:
            raise FasterCapError(f'Cannot read scene {args.scene}: {exc}') from exc
        stem = Path(derive_path(str(args.scene), ArtifactKind.FILE, ArtifactFormat.TEXT)).stem
        result = pcb_capacitance(scene, args.report, args.net, expected_input=(
            args.input_list if args.input_list is not None else f'{stem}.lst'))
        if args.native_matrix:
            data = MessageToJson(result.native, preserving_proto_field_name=True)
            with args.native_matrix.open('x', encoding='utf-8') as stream:
                stream.write(data + '\n')
        print_capacitance('Native matrix with all other conductors held at zero volts', result.clamped, args.net)
        if result.zero_floating_charge is not None:
            print_capacitance('Named-terminal response with zero net charge on each floating body',
                              result.zero_floating_charge, args.net)
    except (FasterCapError, ExportError, ValueError, OSError) as exc:
        print(f'{parser.prog}: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    use_utf8_stdio()
    sys.exit(main())
