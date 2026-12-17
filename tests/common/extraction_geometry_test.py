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

"""The extraction geometry: what its reader accepts and rejects, without KLayout."""

import hashlib
import math
from pathlib import Path
import subprocess
import sys
from typing import Callable

import allure
import pytest

from kpex.common.artifacts import ArtifactError, ProtobufEncoding
from kpex.common.connectivity_snapshot import write_connectivity_snapshot
from kpex.common.extraction_geometry import (
    EXTRACTION_GEOMETRY_SCHEMA_VERSION, read_extraction_geometry, write_extraction_geometry,
)
from kpex_protobuf.kpex.geometry.planar_shapes_pb2 import Polygon2D, Ring
from kpex_protobuf.kpex.layout.extraction_geometry_pb2 import ExtractionGeometry
from tests.common.connectivity_snapshot_test import REPO_DIR, device, snapshot

pytestmark = allure.parent_suite('Unit Tests')

SNAPSHOT_SHA256 = hashlib.sha256(snapshot().SerializeToString()).hexdigest()


def ring(*points: int) -> Ring:
    """:param points: x0, y0, x1, y1, …"""
    result = Ring()
    for x, y in zip(points[::2], points[1::2]):
        result.points.add(x=x, y=y)
    return result


def polygon(*points: int) -> Polygon2D:
    return Polygon2D(outer=ring(*points))


def geometry() -> ExtractionGeometry:
    """
    The shapes of the snapshot's TOP: its nets S, G and D (1 to 3) on the layers poly and diff, and the regions of
    the gate G and of the last terminal B of its MOSFET. Each ring has the fewest points, 3, or 4.
    """
    result = ExtractionGeometry(schema_version=EXTRACTION_GEOMETRY_SCHEMA_VERSION, kpex_version='0.0.0',
                                connectivity_snapshot_sha256=SNAPSHOT_SHA256, database_unit_um=0.001,
                                device_modeling=ExtractionGeometry.WHITE_BOX)
    result.layout_bounds.lower_left.x, result.layout_bounds.lower_left.y = -10, -10
    result.layout_bounds.upper_right.x, result.layout_bounds.upper_right.y = 100, 100
    poly = result.layers.add(id=1, lvs_layer_name='poly')
    poly.net_shapes.add(net_id=2).polygons.append(polygon(40, 0, 60, 0, 50, 90))
    diff = result.layers.add(id=2, lvs_layer_name='diff')
    with_hole = polygon(0, 0, 40, 0, 40, 40, 0, 40)
    with_hole.holes.append(ring(10, 10, 20, 10, 20, 20))
    diff.net_shapes.add(net_id=1).polygons.append(with_hole)
    diff.net_shapes.add(net_id=3).polygons.extend([polygon(60, 0, 100, 0, 100, 40, 60, 40),
                                                   polygon(60, 50, 100, 50, 100, 90)])
    result.terminal_regions.add(device_id=1, terminal_index=1, layer_id=1).polygons.append(
        polygon(40, 0, 60, 0, 50, 40))
    result.terminal_regions.add(device_id=1, terminal_index=3, layer_id=2).polygons.append(
        polygon(0, 0, 10, 0, 10, 10))
    return result


def written(tmp_path: Path, changed: ExtractionGeometry) -> Path:
    """
    :return: the path of the geometry written to tmp_path, in binary protobuf
    """
    reference = write_extraction_geometry(tmp_path / 'geometry.pb', tmp_path, changed, snapshot(), SNAPSHOT_SHA256)
    return tmp_path / reference.path


def read(path: Path) -> ExtractionGeometry:
    return read_extraction_geometry(path, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), snapshot=snapshot(),
                                    snapshot_sha256=SNAPSHOT_SHA256)


@pytest.mark.parametrize('encoding', list(ProtobufEncoding))
def test_geometry_reads_back_unchanged(tmp_path: Path, encoding: ProtobufEncoding):
    reference = write_extraction_geometry(tmp_path / f'geometry{encoding.suffix}', tmp_path, geometry(), snapshot(),
                                          SNAPSHOT_SHA256)
    assert reference.path == f'geometry{encoding.suffix}'
    assert read_extraction_geometry(tmp_path / reference.path, sha256=reference.sha256, snapshot=snapshot(),
                                    snapshot_sha256=SNAPSHOT_SHA256) == geometry()


def set_bounds(changed: ExtractionGeometry, x0: int, y0: int, x1: int, y1: int):
    bounds = changed.layout_bounds
    bounds.lower_left.x, bounds.lower_left.y, bounds.upper_right.x, bounds.upper_right.y = x0, y0, x1, y1


def diff(changed: ExtractionGeometry) -> ExtractionGeometry.Layer:
    return changed.layers[1]


# NOTE: what would put shapes on the wrong net, terminal or layer, scale them wrongly, or make polygons of them
#       that are none, at the boundaries of the ranges, counts and references
@pytest.mark.parametrize('change,message', [
    (lambda g: setattr(g, 'schema_version', 0), 'unsupported schema version 0, supported: 1'),
    (lambda g: setattr(g, 'schema_version', 2), 'unsupported schema version 2, supported: 1'),
    (lambda g: setattr(g, 'connectivity_snapshot_sha256', ''), "is no SHA256 digest: ''"),
    (lambda g: setattr(g, 'connectivity_snapshot_sha256', SNAPSHOT_SHA256.upper()), 'is no SHA256 digest'),
    (lambda g: setattr(g, 'connectivity_snapshot_sha256', '0' * 64),
     f'it is of the connectivity snapshot {"0" * 64}, not of {SNAPSHOT_SHA256}'),
    (lambda g: setattr(g, 'database_unit_um', 0.0), 'the database unit is not positive and finite: 0.0 µm'),
    (lambda g: setattr(g, 'database_unit_um', -0.001), 'the database unit is not positive and finite: -0.001 µm'),
    (lambda g: setattr(g, 'database_unit_um', math.nan), 'the database unit is not positive and finite: nan µm'),
    (lambda g: setattr(g, 'database_unit_um', math.inf), 'the database unit is not positive and finite: inf µm'),
    (lambda g: g.ClearField('layout_bounds'), 'the layout bounds are missing'),
    (lambda g: set_bounds(g, 1, 0, 0, 0), 'the layout bounds are inverted: lower left (1, 0), upper right (0, 0)'),
    (lambda g: set_bounds(g, 0, 1, 0, 0), 'the layout bounds are inverted: lower left (0, 1), upper right (0, 0)'),
    (lambda g: setattr(g, 'device_modeling', ExtractionGeometry.DEVICE_MODELING_UNSPECIFIED),
     'unsupported device modeling 0, supported: WHITE_BOX, BLACK_BOX'),
    (lambda g: setattr(g, 'device_modeling', 3), 'unsupported device modeling 3'),
    (lambda g: setattr(g.layers[0], 'id', 0), 'a layer has ID 0, IDs are positive'),
    (lambda g: setattr(diff(g), 'id', 1), 'a layer has the ID 1 of another'),
    (lambda g: setattr(diff(g), 'lvs_layer_name', ''), 'layer 2 has no LVS layer name'),
    (lambda g: setattr(diff(g), 'lvs_layer_name', 'poly'), "the LVS layer name 'poly' is not unique"),
    (lambda g: setattr(diff(g).net_shapes[1], 'net_id', 0),
     "shapes on layer 'diff' refer to net 0, which the top circuit of the snapshot lacks"),
    (lambda g: setattr(diff(g).net_shapes[1], 'net_id', 5),
     "shapes on layer 'diff' refer to net 5, which the top circuit of the snapshot lacks"),
    (lambda g: setattr(diff(g).net_shapes[1], 'net_id', 1), "layer 'diff' has the shapes of net 1 more than once"),
    (lambda g: setattr(g.terminal_regions[0], 'device_id', 2),
     'the region of terminal 1 of device 2 refers to a device that the top circuit of the snapshot lacks'),
    (lambda g: setattr(g.terminal_regions[1], 'terminal_index', 4),
     'the region of terminal 4 of device 1 refers to a terminal its device lacks, which has 4 terminals'),
    (lambda g: setattr(g.terminal_regions[1], 'layer_id', 3),
     'the region of terminal 3 of device 1 refers to layer 3, which the geometry lacks'),
    (lambda g: g.terminal_regions.add().CopyFrom(g.terminal_regions[0]),
     'the region of terminal 1 of device 1 on layer 1 is there more than once'),
    (lambda g: g.layers[0].net_shapes[0].polygons[0].outer.points.pop(),
     "a polygon of net 2 on layer 'poly' has an outer ring of 2 points, not at least 3"),
    (lambda g: diff(g).net_shapes[0].polygons[0].holes[0].points.pop(),
     "a polygon of net 1 on layer 'diff' has a hole of 2 points, not at least 3"),
    (lambda g: g.terminal_regions[0].polygons[0].outer.ClearField('points'),
     'a polygon of the region of terminal 1 of device 1 on layer 1 has an outer ring of 0 points'),
    # NOTE: a hole as a cutline of the outer ring, which retraces it, as the layout can have it
    (lambda g: g.layers[0].net_shapes[0].polygons[0].outer.CopyFrom(
        ring(0, 0, 0, 90, 10, 90, 10, 10, 90, 10, 90, 90, 0, 90, 0, 100, 100, 100, 100, 0)),
     "a polygon of net 2 on layer 'poly' has an outer ring that passes the point (0, 90) twice"),
    # NOTE: a ring closed explicitly, whose last point is its first
    (lambda g: diff(g).net_shapes[0].polygons[0].holes[0].points.add(x=10, y=10),
     "a polygon of net 1 on layer 'diff' has a hole that passes the point (10, 10) twice"),
    (lambda g: g.terminal_regions[1].polygons[0].outer.points.add(x=10, y=0),
     'a polygon of the region of terminal 3 of device 1 on layer 2 has an outer ring that passes the point (10, 0) '
     'twice'),
])
def test_invalid_geometry_is_rejected(tmp_path: Path, change: Callable[[ExtractionGeometry], None], message: str):
    changed = geometry()
    change(changed)
    path = tmp_path / 'geometry.pb'
    with pytest.raises(ArtifactError, match='Invalid extraction geometry') as rejected_write:
        write_extraction_geometry(path, tmp_path, changed, snapshot(), SNAPSHOT_SHA256)
    assert message in str(rejected_write.value)
    assert not path.exists()
    # NOTE: as another producer could write it
    path.write_bytes(changed.SerializeToString())
    with pytest.raises(ArtifactError, match='Invalid extraction geometry') as rejected_read:
        read(path)
    assert message in str(rejected_read.value)


@pytest.mark.parametrize('change', [
    # the smallest database unit, and bounds of a single point
    lambda g: setattr(g, 'database_unit_um', 5e-324),
    lambda g: set_bounds(g, 0, 0, 0, 0),
    # devices whose shapes are left out
    lambda g: setattr(g, 'device_modeling', ExtractionGeometry.BLACK_BOX),
    # a layer without net shapes, only with a terminal region, and a net without polygons
    lambda g: diff(g).ClearField('net_shapes'),
    lambda g: diff(g).net_shapes[1].ClearField('polygons'),
    # a terminal with regions on two layers, the substrate net B, the largest layer ID
    lambda g: g.terminal_regions.add(device_id=1, terminal_index=1, layer_id=2).polygons.append(
        polygon(40, 0, 60, 0, 50, 40)),
    lambda g: diff(g).net_shapes.add(net_id=4).polygons.append(polygon(0, 50, 10, 50, 10, 60)),
    lambda g: (setattr(diff(g), 'id', 2 ** 64 - 1), setattr(g.terminal_regions[1], 'layer_id', 2 ** 64 - 1)),
    # coordinates beyond those of KLayout, which only the reading tool rejects
    lambda g: set_bounds(g, -2 ** 63, -2 ** 63, 2 ** 63 - 1, 2 ** 63 - 1),
    # no layers
    lambda g: (g.ClearField('layers'), g.ClearField('terminal_regions')),
], ids=['smallest-dbu', 'point-bounds', 'black-box', 'terminal-layer-only', 'net-without-polygons',
        'terminal-on-two-layers', 'substrate-net', 'largest-layer-id', 'int64-coordinates', 'no-layers'])
def test_valid_geometry_is_accepted(tmp_path: Path, change: Callable[[ExtractionGeometry], None]):
    changed = geometry()
    change(changed)
    assert read(written(tmp_path, changed)) == changed


@pytest.mark.parametrize('operation', ['read', 'write'])
def test_unconnected_gate_cannot_have_a_terminal_region(tmp_path: Path, operation: str):
    # A gate region cuts a channel out of the substrate even if the gate has no net.
    circuit = snapshot()
    device(circuit).terminal_net_ids[1] = 0
    reference = write_connectivity_snapshot(tmp_path / 'snapshot.pb', tmp_path, circuit)
    shapes = geometry()
    shapes.connectivity_snapshot_sha256 = reference.sha256
    path = tmp_path / 'geometry.pb'
    message = 'terminal 1 of device 1 is unconnected'
    if operation == 'write':
        with pytest.raises(ArtifactError, match=message):
            write_extraction_geometry(path, tmp_path, shapes, circuit, reference.sha256)
        assert not path.exists()
    else:
        # Simulate another producer. Both byte digests match, only the connection is missing.
        path.write_bytes(shapes.SerializeToString())
        with pytest.raises(ArtifactError, match=message):
            read_extraction_geometry(path, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                     snapshot=circuit, snapshot_sha256=reference.sha256)


def test_only_terminals_with_regions_need_a_connection(tmp_path: Path):
    # S is disconnected, D connected without a region. G has two disjoint polygons.
    circuit = snapshot()
    device(circuit).terminal_net_ids[0] = 0
    reference = write_connectivity_snapshot(tmp_path / 'snapshot.pb', tmp_path, circuit)
    shapes = geometry()
    shapes.connectivity_snapshot_sha256 = reference.sha256
    shapes.terminal_regions[0].polygons.append(polygon(40, 50, 60, 50, 50, 90))
    path = tmp_path / 'geometry.pb'
    saved = write_extraction_geometry(path, tmp_path, shapes, circuit, reference.sha256)
    assert read_extraction_geometry(path, sha256=saved.sha256, snapshot=circuit,
                                    snapshot_sha256=reference.sha256) == shapes


def test_geometry_of_another_snapshot_is_rejected(tmp_path: Path):
    path = written(tmp_path, geometry())
    with pytest.raises(ArtifactError, match=f'it is of the connectivity snapshot {SNAPSHOT_SHA256}, not of '):
        read_extraction_geometry(path, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), snapshot=snapshot(),
                                 snapshot_sha256='0' * 64)


def test_changed_geometry_is_rejected(tmp_path: Path):
    path = written(tmp_path, geometry())
    sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    changed = geometry()
    changed.layout_bounds.upper_right.x += 1
    path.write_bytes(changed.SerializeToString())
    with pytest.raises(ArtifactError, match=r"has changed \(SHA256 mismatch\)"):
        read_extraction_geometry(path, sha256=sha256, snapshot=snapshot(), snapshot_sha256=SNAPSHOT_SHA256)


@pytest.mark.parametrize('encoding,message', [
    (ProtobufEncoding.BINARY, 'unsupported schema version 0'),
    (ProtobufEncoding.JSON, 'Cannot read protobuf artifact'),
])
def test_empty_file_is_rejected(tmp_path: Path, encoding: ProtobufEncoding, message: str):
    path = tmp_path / f'geometry{encoding.suffix}'
    path.write_bytes(b'')
    with pytest.raises(ArtifactError, match=message):
        read(path)


def test_reader_imports_no_klayout(tmp_path: Path):
    path = written(tmp_path, geometry())
    snapshot_path = tmp_path / 'connectivity.pb'
    snapshot_path.write_bytes(snapshot().SerializeToString())
    script = f'''
import hashlib
import importlib.abc
import sys
class Forbidden(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] == 'klayout':
            raise AssertionError('imports ' + fullname)
sys.meta_path.insert(0, Forbidden())
from pathlib import Path
from kpex.common.connectivity_snapshot import read_connectivity_snapshot
from kpex.common.extraction_geometry import read_extraction_geometry
path, snapshot_path = Path({str(path)!r}), Path({str(snapshot_path)!r})
snapshot_sha256 = hashlib.sha256(snapshot_path.read_bytes()).hexdigest()
geometry = read_extraction_geometry(path, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                    snapshot=read_connectivity_snapshot(snapshot_path), snapshot_sha256=snapshot_sha256)
print(geometry.layers[0].lvs_layer_name)
'''
    result = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, encoding='utf-8',
                            cwd=REPO_DIR)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'poly', result.stderr
