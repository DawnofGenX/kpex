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

"""Translate registered PCB artwork and its physical stack into a PEX25D coupon."""

from fractions import Fraction
import hashlib
import math
from pathlib import Path
from typing import Any, Iterator, List, Mapping, Optional, Tuple, Union
from urllib.parse import quote

from google.protobuf.json_format import ParseError
import klayout.db as kdb

from kpex.gerber.artwork import BoardArtwork, read_artwork
from kpex.gerber.commands import GerberError
from kpex.gerber.inventory import FileMapping
from kpex.gerber.connectivity import BoardConnectivity, TerminalSeed, reconstruct_nets
from kpex.klayout.extraction_geometry import polygon_message, simple_polygons
from kpex.klayout.lvsdb_extractor import LVSDBError
from kpex.pcb_stackup import (StackConflictPolicy, bare_board_file, board_grid_coordinate, load_board_stackup,
                              with_board_job)
from kpex.pex25d.diagnostics import DiagnosticsReport
from kpex.plugin_api.v1 import ImporterError, PEX25DImporter
from kpex.tech_info import TechDefError
from kpex.util.protobuf_json import parse_protobuf_json
from kpex_protobuf.kpex.gerber.coupon_import_pb2 import GerberCouponSettings
from kpex_protobuf.kpex.pex25d.pex25d_capabilities_pb2 import REQUIRED_CAPABILITY_DIELECTRIC_SLAB_FOOTPRINTS
from kpex_protobuf.kpex.pex25d.pex25d_dielectric_pb2 import DIELECTRIC_KIND_SLAB, SlabFootprint
from kpex_protobuf.kpex.pex25d.pex25d_domain_pb2 import DomainBox
from kpex_protobuf.kpex.pex25d.pex25d_file_pb2 import PEX25DFile, ShapeRecord
from kpex_protobuf.kpex.pex25d.pex25d_units_pb2 import Units
from kpex_protobuf.kpex.tech.process_stack_pb2 import BoardStackup
from kpex_protobuf.kpex.tech.tech_catalog_pb2 import TechnologyDataset


def _validate_settings(settings: GerberCouponSettings):
    if settings.HasField('plating_um') and (not math.isfinite(settings.plating_um) or settings.plating_um <= 0):
        raise ImporterError('plating_um must be finite and positive')
    for value in (settings.air_above_um, settings.air_below_um):
        if not math.isfinite(value) or value < 0:
            raise ImporterError('air_above_um and air_below_um must be finite and nonnegative')
    reference = settings.electrical_reference
    if reference.exterior not in (reference.OPEN, reference.GROUNDED):
        raise ImporterError('Specify electrical_reference.exterior as OPEN or GROUNDED')
    if reference.HasField('box') != (reference.exterior == reference.GROUNDED):
        raise ImporterError('An explicit exterior wall box applies only to GROUNDED and is required there')
    for seed in settings.seeds:
        if not (seed.net and seed.layer and seed.HasField('x_um') and seed.HasField('y_um')
                and math.isfinite(seed.x_um) and math.isfinite(seed.y_um)):
            raise ImporterError('Each net seed needs a net, copper layer, and finite x_um and y_um')


def _coupon_domain(board: BoardArtwork, stack: BoardStackup, grid: Fraction) -> DomainBox:
    bounds = board.profile.bbox()
    if board.profile.merged().count() != 1:
        raise ImporterError('The board profile must enclose one connected outline; panels are unsupported')
    domain = DomainBox()
    low, high = domain.box.lower_left, domain.box.upper_right
    low.x, low.y = bounds.left, bounds.bottom
    high.x, high.y = bounds.right, bounds.top
    first, last = stack.layers[0], stack.layers[-1]
    low.z = board_grid_coordinate(Fraction(str(first.z_um.value)), grid)
    high.z = board_grid_coordinate(Fraction(str(last.z_um.value)) + Fraction(str(last.thickness_um.value)), grid)
    return domain


def _polygons(region: kdb.Region) -> Iterator[kdb.Polygon]:
    # Mask windows and copper cutouts can touch at a corner. PEX25D needs
    # simple rings even when the planar compositor produces a kissing vertex.
    for polygon in region.each_merged():
        yield from simple_polygons(polygon)


def _footprint(file: PEX25DFile, region: kdb.Region) -> SlabFootprint:
    if REQUIRED_CAPABILITY_DIELECTRIC_SLAB_FOOTPRINTS not in file.required_capabilities:
        file.required_capabilities.append(REQUIRED_CAPABILITY_DIELECTRIC_SLAB_FOOTPRINTS)
    return SlabFootprint(polygons=[polygon_message(polygon) for polygon in _polygons(region)])


def _add_copper(file: PEX25DFile, region: kdb.Region, body: str, layer: str):
    for polygon in _polygons(region):
        shape = file.shapes.add(conductor=body, layer=layer)
        if polygon.is_box():
            shape.kind = ShapeRecord.SHAPE_KIND_BOX
            box = polygon.bbox()
            shape.box.lower_left.x, shape.box.lower_left.y = box.left, box.bottom
            shape.box.upper_right.x, shape.box.upper_right.y = box.right, box.top
        else:
            shape.kind = ShapeRecord.SHAPE_KIND_POLYGON
            shape.polygon.CopyFrom(polygon_message(polygon))


def _place_board_materials(file: PEX25DFile, board: BoardArtwork, connectivity: BoardConnectivity,
                           foils: List[str]):
    # Copper already includes the wall cross-section on every foil, even inside
    # an inner-plane antipad. Fill the intervening gaps with the same component's
    # annulus, stopping exactly at each foil face.
    plated = [component for component in connectivity.components if not component.barrel.is_empty()]
    laminate = board.profile - connectivity.bores
    for component in plated:
        laminate -= component.barrel
    if laminate.is_empty():
        raise ImporterError('Board edges and bores leave no laminate')
    if not (laminate ^ kdb.Region(board.profile.bbox())).is_empty():
        footprint = _footprint(file, laminate)
        for slab in file.dielectrics:
            slab.slab.footprint.CopyFrom(footprint)
    if plated:
        names = {layer.name for layer in [*file.metals, *file.dielectrics]}
        for index, (above, below) in enumerate(zip(foils, foils[1:]), 1):
            name = f'barrel.L{index}-L{index + 1}'
            if name in names:
                raise ImporterError(f'Stack profile {name!r} collides with the through-barrel profile')
            file.vias.add(name=name, connects_below=below, connects_above=above)
            for component in plated:
                _add_copper(file, component.barrel, component.name, name)


def _place_solder_masks(file: PEX25DFile, board: BoardArtwork, connectivity: BoardConnectivity,
                        stack: BoardStackup, grid: Fraction):
    scenario = stack.material_scenarios[0]
    names = {layer.name for layer in [*file.metals, *file.vias, *file.dielectrics]}
    for side, index, direction, layer, mask in (
            ('Top', 1, 1, stack.layers[-1], scenario.top_mask),
            ('Bot', len(board.copper), -1, stack.layers[0], scenario.bottom_mask)):
        if side not in board.masks or not mask.HasField('relative_permittivity'):
            raise ImporterError(f'Supply Soldermask,{side} artwork and coating data or set bare_board=true')
        # A plated wall can be present at an outer foil without an annular pad.
        # No mask tenting or sidewall wrap is inferred from planar artwork.
        copper = kdb.Region()
        for component in connectivity.components:
            if index in component.copper:
                copper += component.copper[index]
        material = board.masks[side] - connectivity.bores
        on_copper, on_laminate = material & copper, material - copper
        thickness = Fraction(str(layer.thickness_um.value))
        origin = Fraction(str(layer.z_um.value)) + (thickness if direction < 0 else 0)
        field_height = Fraction(str(mask.over_laminate_um.value))
        copper_height = thickness + Fraction(str(mask.over_copper_um.value))
        # Heights increase outward from the laminate on either side. A thick
        # field coating can reach past the foil, so partition its common
        # interval with the pad coating into a single, disjoint PEX25D slab.
        heights = sorted({Fraction(0), field_height, thickness, copper_height})
        for lo, hi in zip(heights, heights[1:]):
            covers_field = lo < field_height
            covers_copper = thickness <= lo < copper_height
            if covers_field and covers_copper:
                region, surface = material, 'continuous'
            elif covers_field:
                region, surface = on_laminate, 'laminate' if lo == 0 else 'laminate.outer'
            elif covers_copper:
                region, surface = on_copper, 'copper'
            else:
                continue
            if region.is_empty():
                continue
            name = f'{side}Mask.{surface}'
            if name in names:
                raise ImporterError(f'Stack profile {name!r} collides with the solder mask')
            slab = file.dielectrics.add(name=name, kind=DIELECTRIC_KIND_SLAB,
                                        permittivity=mask.relative_permittivity.value).slab
            slab.zlow, slab.zhigh = sorted(board_grid_coordinate(origin + direction * height, grid)
                                            for height in (lo, hi))
            slab.footprint.CopyFrom(_footprint(file, region))
    entry = next(m for m in file.metadata if m.key == 'solder_mask')
    entry.value = 'patterned on both faces, vertical coating over copper and laminate, open bores'


def read_coupon_settings(path: Path) -> Tuple[GerberCouponSettings, bytes]:
    """
    :return: the checked settings, and the bytes they were read from, whose hash the PEX25D file records
    """
    try:
        data = path.read_bytes()
        settings = parse_protobuf_json(data.decode('utf-8'), GerberCouponSettings())
    except (OSError, ParseError, ValueError, RecursionError) as exc:
        raise ImporterError(f'Invalid Gerber coupon settings in {path}: {exc}') from exc
    _validate_settings(settings)
    return settings, data


def import_coupon(source: Path, settings: GerberCouponSettings, settings_data: bytes, selection: TechnologyDataset,
                  *, ipc356: Optional[Path] = None) -> PEX25DFile:
    """
    :param source: the fabrication job, a ZIP archive or a directory
    :param settings: of read_coupon_settings, also its bytes
    :param selection: the board stack and its material scenario, of load_board_stackup, which the settings may name
    :param ipc356: an IPC-D-356 netlist, which names the nets of the copper
    """
    policy = {settings.REJECT: StackConflictPolicy.REJECT, settings.PREFER_JOB: StackConflictPolicy.PREFER_JOB,
              settings.PREFER_PRESET: StackConflictPolicy.PREFER_PRESET}.get(settings.stack_conflicts)
    if policy is None:
        raise ImporterError(f'Unknown Gerber stack conflict policy {settings.stack_conflicts}')
    try:
        mappings = {name: FileMapping(role.file_function, role.file_polarity or None)
                    for name, role in settings.file_mappings.items()}
        board = read_artwork(source, mappings=mappings)
        if board.job:
            uri = ((source / board.job.path).resolve().as_uri() if source.is_dir()
                   else source.resolve().as_uri() + '#' + quote(board.job.path, safe='/'))
            selection = with_board_job(selection, board.job.data, job_uri=uri, conflicts=policy)
        stack = selection.process_stack.board_stackup
        # Gerber's L1 is the top foil. Physical stack plies run from bottom to top.
        foils = [ply.name for ply in reversed(stack.layers) if ply.HasField('copper')]
        if set(board.copper) != set(range(1, len(foils) + 1)):
            raise ImporterError(f'Artwork has {len(board.copper)} copper layers; selected stack has {len(foils)}')
        grid = Fraction(str(board.dbu_um))
        domain = _coupon_domain(board, stack, grid)
        units = Units(length=Units.LENGTH_UNIT_UM, grid_numerator=grid.numerator, grid_denominator=grid.denominator)
        file = bare_board_file(selection, units, domain, settings.electrical_reference)
        seeds = [TerminalSeed(s.net, s.layer, s.x_um / 1000, s.y_um / 1000) for s in settings.seeds]
        connectivity = reconstruct_nets(board, seeds=seeds, drill_free=settings.hole_free,
                                        plating_um=settings.plating_um if settings.HasField('plating_um') else None,
                                        ipc356=ipc356)
    except (GerberError, TechDefError) as exc:
        raise ImporterError(f'{source}: {exc}') from exc
    named_nets = {c.name for c in connectivity.components if c.named}
    if 'FLOATING' in named_nets:
        raise ImporterError('Gerber net FLOATING collides with the reserved PEX25D floating-body identifier')
    if settings.electrical_reference.net and settings.electrical_reference.net not in named_nets:
        raise ImporterError(f'Finite reference net {settings.electrical_reference.net!r} has no identified copper')
    try:
        for component in connectivity.components:
            file.conductors.add(name=component.name, net=component.name if component.named else 'FLOATING')
            for layer, region in component.copper.items():
                _add_copper(file, region, component.name, foils[layer - 1])
        _place_board_materials(file, board, connectivity, foils)
        if not settings.bare_board:
            _place_solder_masks(file, board, connectivity, stack, grid)
        low, high = file.domain_box.box.lower_left, file.domain_box.box.upper_right
        # An etched-away outer foil contributes no material. The
        # enclosing air starts at surviving copper, laminate or mask.
        active = {shape.layer for shape in file.shapes}
        material = [metal for metal in file.metals if metal.name in active]
        material.extend(d.slab for d in file.dielectrics)
        bottom = min(layer.zlow for layer in material)
        top = max(layer.zhigh for layer in material)
        low.z = board_grid_coordinate(bottom * grid - Fraction(str(settings.air_below_um)), grid)
        high.z = board_grid_coordinate(top * grid + Fraction(str(settings.air_above_um)), grid)
    except (LVSDBError, TechDefError) as exc:
        raise ImporterError(f'{source}: {exc}') from exc
    if file.vias:
        file.metadata.add(key='through_hole_plating_um', value=str(settings.plating_um))
    file.metadata.add(key='gerber_settings_sha256', value=hashlib.sha256(settings_data).hexdigest())
    if board.job:
        file.metadata.add(key='gerber_job_sha256', value=hashlib.sha256(board.job.data).hexdigest())
        file.metadata.add(key='stack_conflict_policy', value=policy.value)
    return file


class GerberCouponImporter(PEX25DImporter):
    def import_file(self, input_file_path: str, *, supporting_files: Optional[Mapping[str, str]] = None,
                    options: Optional[Mapping[str, Any]] = None,
                    report: Optional[DiagnosticsReport] = None) -> PEX25DFile:
        supporting = supporting_files or {}
        if options:
            raise ImporterError('Use the Gerber settings protobuf JSON file for coupon options')
        if 'settings' not in supporting or supporting.keys() - {'settings', 'stack', 'ipc356'}:
            raise ImporterError('Gerber import requires --supporting settings=PATH; optional inputs are stack and ipc356')
        settings, data = read_coupon_settings(Path(supporting['settings']))
        if bool(settings.stack_preset) == ('stack' in supporting):
            raise ImporterError('Select exactly one stack_preset or --supporting stack=PATH')
        preset: Union[str, Path] = settings.stack_preset if settings.stack_preset else Path(supporting['stack'])
        source = Path(input_file_path)
        try:
            # Validate the stack and material choice before rendering artwork.
            selection = load_board_stackup(preset, settings.material_scenario)
        except TechDefError as exc:
            raise ImporterError(f'{source}: {exc}') from exc
        return import_coupon(source, settings, data, selection,
                             ipc356=Path(supporting['ipc356']) if 'ipc356' in supporting else None)
