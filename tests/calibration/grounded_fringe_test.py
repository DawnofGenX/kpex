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

"""Grounded fringe qualification and coefficient-independent error bound."""

from pathlib import Path
import tarfile
from typing import Dict

import numpy as np
import pytest

from kpex.calibration.fringe_fit import FringeGeometry, FringeModel
from kpex.calibration.qualification import charge_rows
from kpex.common.artifacts import read_message, sha256_file
from kpex_protobuf.kpex.calibration.patterns_pb2 import PatternSetSpecification, TRAINING
from kpex_protobuf.kpex.calibration.qualification_pb2 import (
    CalibrationQualificationReport, CalibrationQualificationStatus as Status,
    CalibrationQualificationStudy, CalibrationRefinementAxis as Axis,
)
from kpex_protobuf.kpex.calibration.workflow_pb2 import CalibrationWorkflowSpecification
from kpex_protobuf.kpex.result.capacitance_matrix_pb2 import CapacitanceDerivation as Derivation
from tests.common.calibration_fringe_evidence import FRINGE_EXAMPLE
from tests.common.calibration_palace_evidence import check_batch_measurement
from tests.common.numeric_assertions import approx


# The core-only bound uses the study and these published decisions. The
# plugin check below verifies the exclusions against the qualification report.
REJECTED = 'w138_r046_oN023_l016'
INCOMPLETE = {'w046_r138_o115_l012': ('B', 'A', 9.95207, 8.19980),
              'w069_r138_oN046_l016': ('A', 'B', 59.85763, 49.89170)}


@pytest.fixture(scope='module')
def fringe(tmp_path_factory: pytest.TempPathFactory) -> Path:
    evidence = FRINGE_EXAMPLE / 'evidence/palace-grounded-fringe'
    root = tmp_path_factory.mktemp('grounded-fringe')
    path = evidence / 'native.tar.xz'
    assert (evidence / 'SHA256SUMS').read_text(encoding='ascii') == f'{sha256_file(path)}  {path.name}\n'
    with tarfile.open(path, 'r:xz') as archive:
        archive.extractall(root, filter='data')
    return root / 'fringe'


def test_grounded_fringe_qualification(fringe: Path):
    pytest.importorskip('klayout_pex_plugins.palace.options')
    workflow = read_message(fringe / 'workflow.pb.json', CalibrationWorkflowSpecification())
    study = read_message(fringe / 'study.pb.json', CalibrationQualificationStudy())
    report = read_message(fringe / 'qualification.pb.json', CalibrationQualificationReport())
    assert report.study == study and report.study_sha256 == sha256_file(fringe / 'study.pb.json')
    assert study.tolerance == workflow.tolerance
    assert (study.tolerance.absolute_floor_f, study.tolerance.relative_tolerance) == approx((2e-18, 0.02))
    assert workflow.fit.residual_budget_f == approx(1e-17)
    assert list(workflow.fit.validation_offsets_um) == ['-0.92']
    hashes = {item.id: item.collection.sha256 for item in study.collections}
    assert len(hashes) == 160
    assert len(report.cases) == 16
    runs = {run.id: run for run in workflow.runs}
    for case, spec, design in zip(report.cases, study.cases, workflow.cases, strict=True):
        name = case.case_id
        assert name == spec.case_id == design.case_id
        assert case.status == (Status.REJECTED if name == REJECTED else
                               Status.INCOMPLETE if name in INCOMPLETE else Status.STABILIZED)
        stages = {}
        for axis, source in zip(spec.refinements, design.refinements, strict=True):
            assert axis.axis == source.axis
            for key, stage in zip(axis.collection_ids, source.collection_ids, strict=True):
                assert stages.setdefault(key, stage) == stage
        assert set(stages.values()) == runs.keys() and len(stages) == 10
        assert stages[spec.reference_collection_id] == 'reference'
        matrices = {}
        for key, stage in stages.items():
            directory = fringe / 'cases' / name / stage
            assert sha256_file(directory / 'collection.pb.json') == hashes.pop(key)
            energy, charge = check_batch_measurement(directory, runs[stage])
            assert list(energy.conductor_ids) == list(charge.conductor_ids) == ['subs', 'A', 'B']
            matrices[key] = {Derivation.FIELD_ENERGY: charge_rows(energy),
                             Derivation.SURFACE_CHARGE: charge_rows(charge)}
            if stage == 'reference':
                assert energy == case.reference_native_matrix
            if name == REJECTED and stage == 'mesh-coarse':
                values = -charge_rows(charge) * 1e18
                assert sorted([values[1, 2], values[2, 1]]) == approx([2011.204, 2056.374], rel=3e-7)
                assert abs(values[1, 2] - values[2, 1]) > 0.02 * max(values[1, 2], values[2, 1])
        failures = []
        order = ['subs', 'A', 'B']
        assert len(case.refinements) == 4
        for axis in case.refinements:
            assert axis.status == (case.status if axis.axis == Axis.INITIAL_MESH_SIZE else Status.STABILIZED)
            assert axis.changes[-1].within_budget
            for step, change in enumerate(axis.changes):
                # The reference sets each directed allowance.
                assert change.entries
                for item in change.entries:
                    entry = item.entry
                    a, b = entry.charge_conductor_id, entry.excitation_conductor_id
                    i, j = order.index(a), order.index(b)
                    keys = (change.previous_collection_id, change.next_collection_id, spec.reference_collection_id)
                    previous, current, reference = (matrices[key][entry.derivation][i, j] for key in keys)
                    limit = max(2e-18, 0.02 * abs(reference))
                    assert item.signed_delta_f == approx(current - previous)
                    assert item.allowed_change_f == approx(limit)
                    if abs(current - previous) > limit:
                        assert (axis.axis, step, entry.derivation) == (Axis.INITIAL_MESH_SIZE, 0, Derivation.SURFACE_CHARGE)
                        failures.append((a, b, round(abs(current - previous) * 1e18, 5), round(limit * 1e18, 5)))
        assert failures == ([INCOMPLETE[name]] if name in INCOMPLETE else [])
    assert not hashes


def test_grounded_fringe_lower_bound(fringe: Path):
    # Recompute the certificate from energy CSVs even on a core-only checkout.
    # Exclude non-stabilized cases and BOTH types of holdout before using lengths.
    study = read_message(fringe / 'study.pb.json', CalibrationQualificationStudy())
    model = FringeModel(147.57e-18, 8.0, True)
    groups: Dict[FringeGeometry, Dict[float, float]] = {}
    for case in study.cases:
        if case.case_id == REJECTED or case.case_id in INCOMPLETE:
            continue
        path = fringe / 'cases' / case.case_id / 'reference'
        pattern, = read_message(path / 'patterns.json', PatternSetSpecification()).patterns
        geometry = pattern.directional_fringe
        if pattern.role != TRAINING or float(geometry.lateral_offset_um) == -0.92:
            continue
        assert pattern.id == case.case_id and float(pattern.length_um) != 12
        section = FringeGeometry(float(pattern.width_um), float(geometry.receiver_width_um),
                                 float(geometry.lateral_offset_um))
        values = np.loadtxt(path / 'terminal-C.csv', delimiter=',', skiprows=1, encoding='utf-8')
        assert values.shape == (3, 4) and values[1, 3] == values[2, 2] < 0
        groups.setdefault(section, {})[float(pattern.length_um)] = -values[1, 3] * 1e18
    assert [sorted(samples) for samples in groups.values()] == [[4, 8], [4, 8, 16], [4, 8]]
    rows, observed = [], []
    for index, (section, samples) in enumerate(groups.items()):
        first, second, width = model.basis(section)
        for length, coupling in sorted(samples.items()):
            rows.append([first * length, second * length, *np.eye(3)[index]])
            observed.append(coupling - model.overlap_f_per_um2 * 1e18 * width * length)
    design, y = np.array(rows), np.array(observed)
    # Differences remove the three intercepts. A left null vector removes
    # both directional coefficients, including for unrestricted signed fits.
    start, end = [0, 2, 5], [1, 4, 6]
    differences = (design[end] - design[start])[:, :2]
    weights = np.cross(differences[:, 0], differences[:, 1])
    weights /= np.abs(weights).sum()
    assert tuple(y[end] - y[start]) == approx((361.309797, 421.430311, 344.994176), rel=2e-9)
    bound = abs(weights @ (y[end] - y[start])) / 2
    assert bound == approx(104.321242, rel=5e-9)

    # Six signed endpoint errors determine five model parameters and E.
    # The seventh point (8 µm at positive offset) must also lie within E.
    signs = np.sign(weights)
    endpoints = start + end
    system = np.column_stack((design[endpoints], np.r_[-signs, signs]))
    solution = np.linalg.solve(system, y[endpoints])
    assert abs(solution[-1]) == approx(bound)
    assert np.max(np.abs(design @ solution[:-1] - y)) == approx(bound)
