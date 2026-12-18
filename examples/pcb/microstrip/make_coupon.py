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

"""Generate a bare Gerber line coupon or coplanar strips in air, then resolve one PEX25D scene."""

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from google.protobuf.json_format import MessageToJson

from kpex import pex25d
from kpex.klayout.native_coordinates import NATIVE_COORDINATE_MAX
from kpex.pcb_stackup import StackConflictPolicy, load_board_stackup
from kpex.tech_info import TechDefError
from kpex_protobuf.kpex.gerber.coupon_import_pb2 import GerberCouponSettings
from kpex_protobuf.kpex.pex25d.pex25d_file_pb2 import PEX25DFile
from kpex_protobuf.kpex.pex25d.pex25d_ground_pb2 import ElectricalReference
from kpex_protobuf.kpex.tech.tech_catalog_pb2 import BoardJobStackup


@dataclass(frozen=True)
class Coupon:
    layers: Optional[int]
    gap_um: Optional[int]
    comparison_depth: bool
    grounded_box: bool

    @staticmethod
    def add_options(parser: argparse.ArgumentParser):
        kind = parser.add_mutually_exclusive_group(required=True)
        kind.add_argument('--layers', choices=(2, 4), type=int, help='bare two- or four-layer board')
        kind.add_argument('--air', action='store_true', help='coplanar air reference without a board')
        parser.add_argument('--gap-um', choices=(300, 350), type=int, help='include coplanar grounds on L1')
        parser.add_argument('--comparison-depth', action='store_true', help='model a 1600 µm core on two layers')
        parser.add_argument('--grounded-box', action='store_true', help='enclose the coupon in a grounded box')

    @classmethod
    def from_options(cls, parser: argparse.ArgumentParser, args: argparse.Namespace) -> 'Coupon':
        if args.layers != 2 and (args.gap_um is not None or args.comparison_depth):
            parser.error('--gap-um and --comparison-depth require --layers 2')
        return cls(args.layers, args.gap_um, args.comparison_depth, args.grounded_box)

    def stem(self, length_mm: int) -> str:
        # Use the same identifier for the scene and the numerical report's input list.
        if self.layers is None:
            line = 'coplanar-air'
        elif self.gap_um:
            line = f'coplanar-{self.gap_um}'
        else:
            line = f'microstrip-{self.layers}'
        if self.comparison_depth:
            line += '-depth1600'
        return f'{line}-{"box" if self.grounded_box else "open"}-{length_mm}mm'


def image(function: str, geometry: str) -> str:
    return (f"%FSLAX46Y46*%\n%MOMM*%\n%TF.FileFunction,{function}*%\n"
            f"%TF.FilePolarity,Positive*%\n%LPD*%\n{geometry}M02*\n")


def rectangle(net: str, width_mm: float, length_mm: int, center_y_nm: int) -> str:
    # Aperture dimensions use mm, while FS coordinates use 10^-6 mm.
    return (f"%ADD10R,{width_mm}X{length_mm}*%\nD10*\n%TO.N,{net}*%\n"
            f"X5000000Y{center_y_nm}D03*\n%TD*%\n")


def air_coupon(length_mm: int, reference: ElectricalReference) -> PEX25DFile:
    # One 6.25 µm grid cell of metal is an explicit modeling assumption. Each
    # finite rail is held at GND by an external connection outside the scene.
    end = (length_mm + 1) * 1000
    far = end + 1000
    source = f"""PEX25D 1.0 REQUIRES CAPABILITIES FINITE_REFERENCE
UNITS LENGTH um GRID 0.001
ELECTRICAL_REFERENCE NET GND EXTERIOR OPEN
DIELECTRIC_BACKGROUND air PERMITTIVITY 1
METAL strip Z_OFFSETS 0 6.25
CONDUCTOR signal SIG
CONDUCTOR left GND
CONDUCTOR right GND
BOX CONDUCTOR signal LAYER strip LL 4875 1000 UR 5125 {end}
BOX CONDUCTOR left LAYER strip LL 1625 0 UR 4625 {far}
BOX CONDUCTOR right LAYER strip LL 5375 0 UR 8375 {far}
DOMAIN_BOX LL 0 0 -500 UR 10000 {far} 506.25
"""
    file = pex25d.read_text(source.encode('utf-8'))
    file.electrical_reference.CopyFrom(reference)
    return file


def board_coupon(output: Path, coupon: Coupon, length_mm: int, reference: ElectricalReference) -> PEX25DFile:
    if coupon.layers is None:
        raise ValueError('A Gerber board requires two or four copper layers')
    artwork = output / 'artwork'
    artwork.mkdir()
    board_length_mm = length_mm + 2
    far_y_nm = board_length_mm * 1_000_000
    center_y_nm = far_y_nm // 2

    outline = ('%ADD10C,0.01*%\nD10*\nG36*\nX0Y0D02*\nX10000000Y0D01*\n'
               f'X10000000Y{far_y_nm}D01*\nX0Y{far_y_nm}D01*\nX0Y0D01*\nG37*\n')
    (artwork / 'outline.gbr').write_text(image('Profile,NP', outline), encoding='ascii')
    settings = GerberCouponSettings(
        stack_preset='jlcpcb-2layer-1.6mm' if coupon.layers == 2 else 'JLC04161H-7628',
        material_scenario='d887', hole_free=coupon.gap_um is None, bare_board=True,
        air_above_um=500, air_below_um=500, electrical_reference=reference)
    if coupon.gap_um:
        # Both 3 mm rails connect to the pour through actual plated holes at
        # y = 0.5 mm. The launch geometry is fixed for all four lengths.
        offset = (125 + coupon.gap_um + 1500) * 1000
        left, right = 5_000_000 - offset, 5_000_000 + offset
        top = (f'%ADD11R,3X{board_length_mm}*%\n' + rectangle('SIG', 0.25, length_mm, center_y_nm)
               + f'D11*\n%TO.N,GND*%\nX{left}Y{center_y_nm}D03*\nX{right}Y{center_y_nm}D03*\n%TD*%\n')
        holes = ('M48\n; #@! TF.FileFunction,Plated,1,2,PTH\nMETRIC\nT01C0.40\n%\nG90\nG05\nT01\n'
                 f'X{left / 1e6:.6f}Y0.5\nX{right / 1e6:.6f}Y0.5\nM30\n')
        (artwork / 'plated.xnc').write_text(holes, encoding='ascii')
        settings.plating_um = 25
    else:
        top = rectangle('SIG', 0.30 if coupon.layers == 2 else 0.20, length_mm, center_y_nm)
    for layer in range(1, coupon.layers + 1):
        face = 'Top' if layer == 1 else 'Bot' if layer == coupon.layers else 'Inr'
        geometry = ''
        if layer == 1:
            geometry = top
        elif layer == 2:
            geometry = rectangle('GND', 10, board_length_mm, center_y_nm)
        source = image(f'Copper,L{layer},{face}', geometry)
        (artwork / f'L{layer}.gbr').write_text(source, encoding='ascii')
    for layer, net in ((1, 'SIG'), (2, 'GND')):
        settings.seeds.add(layer=layer, x_um=5000, y_um=center_y_nm / 1000, net=net)

    path = output / 'settings.pb.json'
    supporting = {'settings': str(path)}
    if coupon.comparison_depth:
        # Register an explicitly modeled alternative through the shared stack
        # selection code so every dependent elevation and source is retained.
        model = BoardJobStackup()
        model.source.id = 'comparison-depth'
        model.source.uri = 'https://github.com/iic-jku/kpex/issues/760'
        model.source.revision = 'D887'
        model.source.description = 'Comparison assumption: 1600 µm between copper faces'
        model.layers.add(name='Core', thickness_um=1600)
        stack = load_board_stackup(settings.stack_preset, settings.material_scenario, job=model,
                                   conflicts=StackConflictPolicy.PREFER_JOB)
        stack_path = output / 'stack.pb.json'
        stack_path.write_text(MessageToJson(stack, preserving_proto_field_name=True) + '\n', encoding='utf-8')
        supporting['stack'] = str(stack_path)
        settings.ClearField('stack_preset')
    path.write_text(MessageToJson(settings, preserving_proto_field_name=True) + '\n', encoding='utf-8')
    return pex25d.import_file(str(artwork), 'gerber', supporting_files=supporting)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='new directory for inputs and resolved scene')
    Coupon.add_options(parser)
    parser.add_argument('--length-mm', type=int, default=10)
    args = parser.parse_args()
    coupon = Coupon.from_options(parser, args)
    # On a 1 nm grid the entire span must fit, including the two 1 mm end
    # margins. At the maximum length each grounded end adds 1 mm of clearance
    # and a shell 1/4 of the shortest (8 mm) inner box side.
    maximum_mm = NATIVE_COORDINATE_MAX // 1_000_000 - (8 if coupon.grounded_box else 2)
    if not 1 <= args.length_mm <= maximum_mm:
        parser.error(f'--length-mm must be between 1 and {maximum_mm}')
    reference = ElectricalReference(net='GND', exterior=ElectricalReference.OPEN)
    if coupon.grounded_box:
        reference.exterior = ElectricalReference.GROUNDED
        # A 12 mm × 8 mm transverse box with 1 mm clearance beyond each board end.
        reference.box.lower_left.x, reference.box.lower_left.y, reference.box.lower_left.z = (
            -1_000_000, -1_000_000, -3_000_000)
        reference.box.upper_right.x, reference.box.upper_right.y, reference.box.upper_right.z = (
            11_000_000, (args.length_mm + 3) * 1_000_000, 5_000_000)
    try:
        args.output.mkdir(parents=True, exist_ok=False)
        if coupon.layers is None:
            source = air_coupon(args.length_mm, reference)
        else:
            source = board_coupon(args.output, coupon, args.length_mm, reference)
        stem = coupon.stem(args.length_mm)
        path = args.output / f'{stem}.pex25d'
        pex25d.write(source, str(path))
        scene = pex25d.resolve(pex25d.read(str(path)), strict=True)
        pex25d.write(scene, str(path) + '.scene.pb')
        print(stem)
    except (OSError, ValueError, TechDefError, pex25d.ImporterError, pex25d.ReadError, pex25d.ResolveError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
