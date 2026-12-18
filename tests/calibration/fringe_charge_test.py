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

"""Integrate the saved FasterCap charge densities independently of the native matrix."""

import json
from pathlib import Path
from typing import Tuple

import numpy as np

from kpex.calibration.qualification import charge_rows
from kpex.common.artifacts import sha256_file
from kpex.fastercap.result_collection import SOURCE_VALUE_SCALE_TO_FARADS
from tests.common.calibration_fringe_evidence import unpack_fringe_pilot
from tests.common.calibration_study_evidence import FULL_ARCHIVES, archived_collection, archived_measurement
from tests.common.numeric_assertions import approx


def _panels(inputs: Path, charge: str, excitation: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Printed vertices in µm, area in µm² and signed free charge per volt in F."""
    parts = []
    for line in (inputs / f'geometry_{excitation}.lst').read_text(encoding='utf-8').splitlines():
        if line.startswith(f'C geometry_{charge}_{excitation}_'):
            _, name, permittivity, *offset = line.split()
            assert tuple(map(float, offset[:3])) == (0, 0, 0)
            with (inputs / name).open(encoding='utf-8') as stream:
                triangles = (row for row in stream if row.startswith(f'T {charge} '))
                data = np.loadtxt(triangles, usecols=(*range(2, 11), -1), ndmin=2, encoding='utf-8')
            # Each conductor can span several dielectrics. The last field
            # needs the relative permittivity of this particular exterior.
            data[:, -1] *= float(permittivity)
            parts.append(data)
    panels = np.concatenate(parts)
    vertices = panels[:, :9].reshape(-1, 3, 3)
    edges = vertices[:, 1:] - vertices[:, :1]
    area = np.linalg.norm(np.cross(edges[:, 0], edges[:, 1]), axis=1) / 2
    assert np.all(area > 0)
    return vertices, area, panels[:, -1] * area * SOURCE_VALUE_SCALE_TO_FARADS


def _charge_inside(vertices: np.ndarray, area: np.ndarray, charge_f: np.ndarray, margin: float) -> float:
    # Clip horizontal triangles against the combined wire footprint expanded
    # on each side. The density is constant within each triangle. Whole-panel
    # assignment by centroid would change the split at the box boundary.
    lower, upper = np.array([-margin, -margin]), np.array([1.61, 4.0]) + margin
    xy = vertices[:, :, :2]
    low, high = xy.min(axis=1), xy.max(axis=1)
    inside = ((low >= lower) & (high <= upper)).all(axis=1)
    intersects = ((high > lower) & (low < upper)).all(axis=1)
    total = charge_f[inside].sum()
    footprint = area[inside].sum()
    for index in np.flatnonzero(intersects & ~inside):
        polygon = list(xy[index])
        for axis in (0, 1):
            for bound, sign in ((lower[axis], 1), (upper[axis], -1)):
                clipped = []
                for p, q in zip(polygon, polygon[1:] + polygon[:1]):
                    a, b = sign * (p[axis] - bound), sign * (q[axis] - bound)
                    if a >= 0:
                        clipped.append(p)
                    if (a >= 0) != (b >= 0):
                        clipped.append(p + (q - p) * (a / (a - b)))
                polygon = clipped
        part = abs(sum(p[0] * q[1] - p[1] * q[0] for p, q in zip(polygon, polygon[1:] + polygon[:1]))) / 2
        footprint += part
        total += charge_f[index] * part / area[index]
    # Both faces must cover the entire rectangle despite the mesh change.
    assert footprint == approx(float(np.prod(upper - lower)), rel=1e-6)
    return float(total)


def test_fringe_substrate_charge_by_face(tmp_path: Path):
    unpack_fringe_pilot(tmp_path, ('panels-24um/collections.tar.xz', 'requalification-24um/collections.tar.xz',
                             'substrate-charge/densities.tar.xz'))
    case = 'w138_r046_oN023_l004'
    splits = []
    for stage, pair_af, faces_af, bottom_absolute_af in [
        ('panel-60', (-227.558259, -229.771480), (-217.89910, -6.894379, -2.764742), 230.17304),
        ('mesh-2', (-218.353654, -229.617207), (-192.93620, -24.29411, -1.123080), 190.20691),
    ]:
        path = tmp_path / 'collected' / stage / 'collection.pb.json'
        measurement = archived_measurement(archived_collection(path, sha256_file(path)), case)
        inputs = tmp_path / stage / 'inputs'
        assert len(measurement.solver_inputs) == 34
        for name, digest in measurement.solver_inputs:
            if FULL_ARCHIVES or not name.endswith('.geo'):
                assert sha256_file(inputs / Path(name).name) == digest

        # The backend verifies the native matrix against the original
        # report. The density replay changes only the path to the same deck.
        report = path.parent / 'runs/cases' / case / 'numerical-report.json'
        original = json.loads(report.read_text(encoding='utf-8'))
        replay = json.loads((inputs.parent / report.name).read_text(encoding='utf-8'))
        assert Path(replay.pop('input_file')).parts[-3:] == (stage, 'inputs', 'geometry.lst')
        del original['input_file']
        assert replay == original

        native = measurement.evaluation.native_matrix
        rows = charge_rows(native)
        subs, b = (list(native.conductor_ids).index(name) for name in ('subs', 'B'))
        pair = rows[subs, b], rows[b, subs]
        assert pair == approx(tuple(value * 1e-18 for value in pair_af), rel=1e-8)

        substrate, upper = native.native_labels[subs], native.native_labels[b]
        vertices, area, charge_f = _panels(inputs, substrate, upper)
        _, _, reverse_f = _panels(inputs, upper, substrate)
        # Six significant coordinate digits and seven density digits leave
        # up to 1.2 ppm difference from the full-precision signed entries here.
        assert (charge_f.sum(), reverse_f.sum()) == approx(pair, rel=2e-6)
        top = (vertices[:, :, 2] == -0.10).all(axis=1)
        bottom = (vertices[:, :, 2] == -0.43).all(axis=1)
        for face in (top, bottom):
            assert area[face].sum() == approx(49.67 * 52.06, rel=5e-7)
        faces = tuple(charge_f[mask].sum() for mask in (top, bottom, ~(top | bottom)))
        assert faces == approx(tuple(value * 1e-18 for value in faces_af), rel=5e-7)
        # A small net bottom contribution can hide large opposite charges.
        assert np.abs(charge_f[bottom]).sum() == approx(bottom_absolute_af * 1e-18, rel=1e-7)
        # Even with a negative net charge the individual panels can have
        # large positive contributions on the grounded conductor.
        positive_af = 224.896023 if stage == 'panel-60' else 178.778522
        assert charge_f[charge_f > 0].sum() == approx(positive_af * 1e-18, rel=1e-7)
        splits.append([
            sum(_charge_inside(vertices[mask], area[mask], charge_f[mask], margin) for mask in (top, bottom))
            for margin in (0.0, 2.1061, 4.2122, 8.4244)
        ])
    # The first three windows exclude most of the net change. At four
    # vertical separations on each side the split is nearly even.
    assert np.subtract(splits[1], splits[0]) == approx(
        (-0.183030e-18, -2.202120e-18, -0.679025e-18, 4.452261e-18), rel=5e-6)
