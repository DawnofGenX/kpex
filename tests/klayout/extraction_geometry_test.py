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
"""
The extraction geometry of KLayout extraction contexts: saved and read, the regions that the capacitance extraction
takes from it are those of the context
"""

from collections import defaultdict
import hashlib
from pathlib import Path
from typing import Dict, Optional, Tuple

import allure
import klayout.db as kdb
import pytest

from kpex.common.artifacts import ArtifactError, ProtobufEncoding
from kpex.common.connectivity_snapshot import validate_connectivity_snapshot
from kpex.common.extraction_geometry import read_extraction_geometry, write_extraction_geometry
from kpex.klayout.connectivity_snapshot import export_connectivity_snapshot
from kpex.klayout.extraction_geometry import (
    KLAYOUT_COORDINATE_MAX, KLAYOUT_COORDINATE_MIN, ExtractionGeometryRegions, export_extraction_geometry,
)
from kpex.klayout.lvsdb_extractor import KLayoutExtractionContext
from kpex.pdk_config import PDK
from kpex.tech_info import TechInfo
from kpex_protobuf.kpex.connectivity.connectivity_snapshot_pb2 import ConnectivitySnapshot
from kpex_protobuf.kpex.layout.extraction_geometry_pb2 import ExtractionGeometry
from tests.common.connectivity_snapshot_test import snapshot as mosfet_snapshot
from tests.common.extraction_geometry_test import SNAPSHOT_SHA256, polygon, ring, set_bounds
from tests.common.extraction_geometry_test import geometry as mosfet_geometry
from tests.common.lvsdb_fixtures import lvsdb_fixture_path
from tests.common.pdk_test_config import PDKName, PDKTestConfig

pytestmark = [allure.parent_suite('Unit Tests'), allure.tag('2.5D', 'Extraction geometry')]


def tech_info(pdk: PDKName) -> TechInfo:
    return TechInfo.from_json(PDK.from_string(str(pdk)).config.tech_pb_json_path, dielectric_filter=None)


def prepared(pdk: PDKName, design: Tuple[str, ...], blackbox: bool,
             lvsdb: Optional[kdb.LayoutVsSchematic] = None) -> KLayoutExtractionContext:
    if lvsdb is None:
        lvsdb = kdb.LayoutVsSchematic()
        lvsdb.read(lvsdb_fixture_path(str(pdk), PDKTestConfig(pdk).gds_path(*design)))
    return KLayoutExtractionContext.prepare_extraction(lvsdb=lvsdb, top_cell=lvsdb.internal_top_cell().name,
                                                       tech=tech_info(pdk), blackbox_devices=blackbox)


def exported(context: KLayoutExtractionContext) -> Tuple[ConnectivitySnapshot, str, ExtractionGeometry]:
    """
    :return: the snapshot of the context, the digest of its bytes, and the geometry of the context
    """
    snapshot = export_connectivity_snapshot(netlist=context.lvsdb.netlist(),
                                            top_cell_name=context.annotated_top_cell.name,
                                            substrate_net_name=context.substrate_net_name,
                                            schematic_device_names=context.schematic_names.device_names,
                                            kpex_version='0.0.0')
    validate_connectivity_snapshot(snapshot)
    snapshot_sha256 = hashlib.sha256(snapshot.SerializeToString(deterministic=True)).hexdigest()
    return snapshot, snapshot_sha256, export_extraction_geometry(context, snapshot, snapshot_sha256, '0.0.0')


def merged_by_properties(region: Optional[kdb.Region]) -> Dict[Tuple, kdb.Region]:
    """
    :return: the merged shapes of the region by their properties (e.g. their net), which the extraction goes by
    """
    shapes: Dict[Tuple, kdb.Region] = defaultdict(kdb.Region)
    for shape in region.each() if region is not None else []:
        shapes[tuple(sorted(shape.properties().items()))].insert(shape.downcast())
    return {properties: region.merged() for properties, region in shapes.items()}


def assert_same_shapes(expected: Optional[kdb.Region], actual: Optional[kdb.Region], what: str):
    expected_shapes, actual_shapes = merged_by_properties(expected), merged_by_properties(actual)
    assert expected_shapes.keys() == actual_shapes.keys(), what
    for properties, shapes in expected_shapes.items():
        assert (shapes ^ actual_shapes[properties]).is_empty(), f'{what}: {properties}'


# NOTE: one design of each PDK, and those of the features that the layer regions depend on. Each in both device
#       modelings, as black boxes leave the device layers out of the regions and mark capacitor plates
@pytest.mark.parametrize('blackbox', [False, True], ids=['white-box', 'black-box'])
@pytest.mark.parametrize('pdk,design', [
    # MOSFETs, whose gates are cut out of the substrate, also rotated and mirrored, whose gate shapes are moved
    # from those of their device abstract
    (PDKName.IHP_SG13G2, ('sg13g2_a21o_1', 'sg13g2_a21o_1.gds.gz')),
    (PDKName.SKY130A, ('inv', 'inv.gds.gz')),
    (PDKName.SKY130A, ('test_patterns', 'nfet_li1_redux_orientations.gds.gz')),
    (PDKName.GF180MCUD, ('test_patterns', 'nfet_10v0_asym_pair_m1.gds.gz')),
    # a MOSFET whose diffusion is not a rectangle
    (PDKName.SKY130A, ('test_patterns', 'sonosfet_star_w0p45_l0p22.gds.gz')),
    # capacitor devices: on an LVS layer that shares a GDS pair with others (sky130A met3_cap and met3_ncap),
    # and with plates of several layers
    (PDKName.IHP_SG13G2, ('sg13g2_pr__cmim', 'cmim.gds.gz')),
    (PDKName.SKY130A, ('cap_mim_m3_w18p9_l5p1', 'cap_mim_m3_w18p9_l5p1.gds.gz')),
    (PDKName.SKY130A, ('cap_vpp_04p4x04p6_l1m1m2_noshield', 'cap_vpp_04p4x04p6_l1m1m2_noshield.gds.gz')),
    # wells, isolated by a deep n-well
    (PDKName.IHP_SG13G2, ('test_patterns', 'single_plate_6um_x_8um_m1_over_isolated_pwell.gds.gz')),
    (PDKName.GF180MCUD, ('test_patterns', 'plates_m1_over_isolated_pwell_and_dnwell.gds.gz')),
    # polygons with holes (ring vias, #717), and diagonal edges
    (PDKName.IHP_SG13G2, ('test_patterns', 'r_ptap_ring_via_stack.gds.gz')),
    (PDKName.IHP_SG13G2, ('test_patterns', 'exclusion_wire_through_octagon.gds.gz')),
    (PDKName.IHP_SG13CMOS5L, ('inductor3_w2u_d25u85_2_turns', 'inductor3_w2u_d25u85_2_turns.gds.gz')),
    # a rotated cell
    (PDKName.IHP_SG13G2, ('test_patterns', 'cut_rotated_cell.gds.gz')),
], ids=lambda value: value[-1] if isinstance(value, tuple) else None)
def test_layer_regions_of_the_saved_geometry_are_those_of_the_context(tmp_path: Path, pdk: PDKName,
                                                                      design: Tuple[str, ...], blackbox: bool):
    context = prepared(pdk, design, blackbox)
    snapshot, snapshot_sha256, geometry = exported(context)
    for encoding in ProtobufEncoding:
        reference = write_extraction_geometry(tmp_path / f'geometry{encoding.suffix}', tmp_path, geometry, snapshot,
                                              snapshot_sha256)
        assert read_extraction_geometry(tmp_path / reference.path, sha256=reference.sha256, snapshot=snapshot,
                                        snapshot_sha256=snapshot_sha256) == geometry, encoding
    regions = ExtractionGeometryRegions(geometry, snapshot, tech_info(pdk))

    assert regions.dbu == context.dbu
    assert regions.blackbox_devices == blackbox
    assert regions.layout_bounds == context.top_cell_bbox()
    assert (regions.mos_channels ^ context.mos_channels).is_empty()
    assert regions.lvs_layer_names_by_gds_pair.keys() <= context.extracted_layers.keys()
    for gds_pair, layer_info in context.extracted_layers.items():
        for mark_device_capacitor_plates in (False, True):
            assert_same_shapes(context.shapes_of_layer(gds_pair, mark_device_capacitor_plates),
                               regions.shapes_of_layer(gds_pair, mark_device_capacitor_plates),
                               f'{gds_pair}, plates marked: {mark_device_capacitor_plates}')
        for source_layer in layer_info.source_layers:
            names = [source_layer.lvs_layer_name]
            assert_same_shapes(context.shapes_of_layer(gds_pair, lvs_layer_names=names),
                               regions.shapes_of_layer(gds_pair, lvs_layer_names=names), f'{gds_pair}, {names}')


def test_device_without_layout_geometry_has_no_terminal_regions():
    # NOTE: as the LVS script can create devices, rather than extract them, e.g. to map models
    lvsdb = kdb.LayoutVsSchematic()
    lvsdb.read(lvsdb_fixture_path('sky130A', PDKTestConfig(PDKName.SKY130A).gds_path('inv', 'inv.gds.gz')))
    top = lvsdb.netlist().circuit_by_name(lvsdb.internal_top_cell().name)
    extracted = next(top.each_device())
    created = top.create_device(extracted.device_class(), 'CREATED')
    for terminal in extracted.device_class().terminal_definitions():
        created.connect_terminal(terminal.id(), extracted.net_for_terminal(terminal.id()))
    context = prepared(PDKName.SKY130A, (), False, lvsdb)

    snapshot, _, geometry = exported(context)

    assert created.device_abstract is None
    terminal_devices = {region.device_id for region in geometry.terminal_regions}
    assert extracted.id() in terminal_devices and created.id() not in terminal_devices


def with_shapes(*polygons) -> ExtractionGeometry:
    """
    :return: the geometry of the MOSFET snapshot, whose net S has the polygons on the layer met1_con of sky130A
    """
    geometry = mosfet_geometry()
    geometry.layers[0].lvs_layer_name = 'met1_con'
    geometry.layers[0].ClearField('net_shapes')
    geometry.layers[0].net_shapes.add(net_id=1).polygons.extend(polygons)
    return geometry


def test_island_in_a_hole_stays_apart_from_its_polygon():
    # NOTE: a polygon with a hole, whose hole has another polygon of the same net in it, which doesn't touch it:
    #       unless the hole stays a hole, the two merge into one polygon without a hole
    with_hole = polygon(0, 0, 100, 0, 100, 100, 0, 100)
    with_hole.holes.append(ring(20, 20, 20, 80, 80, 80, 80, 20))
    island = polygon(40, 40, 60, 40, 60, 60, 40, 60)
    tech = tech_info(PDKName.SKY130A)
    regions = ExtractionGeometryRegions(with_shapes(with_hole, island), mosfet_snapshot(), tech)

    shapes = regions.shapes_of_layer(tech.gds_pair_for_computed_layer_name['met1_con'])

    merged = shapes.merged()
    assert merged.count() == 2
    assert sorted(polygon.holes() for polygon in merged.each()) == [0, 1]
    assert merged.area() == 100 * 100 - 60 * 60 + 20 * 20
    assert {shape.property('net') for shape in shapes.each()} == {'S'}


# NOTE: KLayout's coordinates are 32-bit integers, those of the geometry 64-bit: a point beyond would wrap around
@pytest.mark.parametrize('coordinate,valid', [
    (KLAYOUT_COORDINATE_MAX, True),
    (KLAYOUT_COORDINATE_MAX + 1, False),
    (KLAYOUT_COORDINATE_MIN, True),
    (KLAYOUT_COORDINATE_MIN - 1, False),
])
def test_coordinates_beyond_those_of_klayout_are_rejected(coordinate: int, valid: bool):
    tech = tech_info(PDKName.SKY130A)
    gds_pair = tech.gds_pair_for_computed_layer_name['met1_con']
    shapes = ExtractionGeometryRegions(with_shapes(polygon(0, 0, coordinate, 0, 0, 1)), mosfet_snapshot(), tech)
    bounds = with_shapes()
    set_bounds(bounds, min(coordinate, 0), 0, max(coordinate, 0), 0)
    bounded = ExtractionGeometryRegions(bounds, mosfet_snapshot(), tech)
    if valid:
        assert shapes.shapes_of_layer(gds_pair).bbox().width() == abs(coordinate)
        assert bounded.layout_bounds.width() == abs(coordinate)
    else:
        with pytest.raises(ArtifactError, match=f"A polygon of net 'S' on LVS layer 'met1_con' has the point "
                                                f"\\({coordinate}, 0\\), outside the coordinates of KLayout"):
            shapes.shapes_of_layer(gds_pair)
        with pytest.raises(ArtifactError, match=f'The layout bounds has the point'):
            _ = bounded.layout_bounds
