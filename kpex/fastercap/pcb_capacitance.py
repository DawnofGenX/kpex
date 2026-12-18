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

"""Total net capacitances and directed couplings from a finite PCB scene and a native FasterCap report."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple
import warnings

import numpy as np
from scipy.linalg import LinAlgError, LinAlgWarning, solve

from kpex.common.capacitance_evaluation import charge_rows
from kpex.pex25d.diagnostics import Severity
from kpex.pex25d.electrical import BodyKind, ElectricalBody
from kpex.pex25d.validator import validate
from kpex_protobuf.kpex.pex25d.pex25d_scene_pb2 import PEX25DScene
from kpex_protobuf.kpex.result.capacitance_matrix_pb2 import MaxwellCapacitanceMatrix

from .fastercap_error import FasterCapError
from .numerical_report import read_numerical_report
from .pcb_reference import FasterCapPCBReference
from .result_collection import native_fastercap_matrix


@dataclass(frozen=True)
class DirectedCoupling:
    body: Optional[ElectricalBody]  # None denotes the enclosing shell.
    is_finite_reference: bool
    driven_net_to_body_f: float
    driven_body_to_net_f: float


def reciprocity_error(forward_f: float, reverse_f: float) -> Optional[float]:
    """Absolute directional difference relative to the pair mean magnitude."""
    scale = max(abs(forward_f), abs(reverse_f))
    if not scale:
        return None
    a, b = forward_f / scale, reverse_f / scale
    return 2 * abs(a - b) / (abs(a) + abs(b))


@dataclass(frozen=True)
class NetCapacitance:
    diagonal_f: float
    couplings: Tuple[DirectedCoupling, ...]


@dataclass(frozen=True)
class PCBCapacitance:
    native: MaxwellCapacitanceMatrix
    clamped: NetCapacitance
    zero_floating_charge: Optional[NetCapacitance]


def _net_capacitance(matrix: np.ndarray, selected: str, ids: Sequence[str],
                     bodies: Dict[str, Optional[ElectricalBody]], reference: Optional[str]) -> NetCapacitance:
    i = ids.index(selected)
    return NetCapacitance(float(matrix[i, i]), tuple(
        DirectedCoupling(bodies[name], name == reference, -float(matrix[j, i]), -float(matrix[i, j]))
        for j, name in enumerate(ids) if j != i))


def pcb_capacitance(scene: PEX25DScene, report: Path, net: str, *, expected_input: str) -> PCBCapacitance:
    """Return total capacitance Cii and directed couplings -Q_other/V_drive.

    The native diagonal holds all other conductors at zero volts. In the
    reduced matrix, floating bodies carry zero net charge while other named
    nets and the enclosure remain at zero volts.

    In charge-row form Q = C @ V. Partitioning into retained and floating
    bodies gives the Schur complement Crr - Crf @ solve(Cff, Cfr) under Qf = 0. This preserves
    the direction of each reported charge even when the solve is nonreciprocal.
    """
    if not expected_input or not expected_input.strip():
        raise FasterCapError('Supply the input list filename recorded by FasterCap')
    reference = FasterCapPCBReference.from_scene(scene)
    if reference is None:
        raise FasterCapError('Expected a finite-reference PCB scene')
    diagnostics = validate(scene)
    if diagnostics.num_errors:
        raise FasterCapError('Invalid PCB scene: ' + '\n'.join(
            f'{d.code} {d.message}' for d in diagnostics.diagnostics if d.severity == Severity.ERROR))
    named = {body.name: native for body, native in reference.body_names.items() if body.kind == BodyKind.NET}
    if net not in named:
        raise FasterCapError(f'Unknown named net {net!r}; available: {sorted(named)}')
    if net == scene.electrical_reference.net:
        raise FasterCapError(f'{net!r} is the fixed reference; select the net to excite')
    bodies: Dict[str, Optional[ElectricalBody]] = {
        label: body for body, label in reference.body_names.items()}
    if reference.enclosure_conductor:
        bodies[reference.enclosure_conductor] = None
    floating = {label for label, body in bodies.items() if body and body.kind == BodyKind.FLOATING_BODY}

    parsed = read_numerical_report(report, expected_input=expected_input)
    native = native_fastercap_matrix(parsed, bodies.keys())
    ids = list(native.conductor_ids)
    matrix = charge_rows(native)
    selected = named[net]
    clamped = _net_capacitance(matrix, selected, ids, bodies, reference.reference_conductor)
    if not floating:
        return PCBCapacitance(native, clamped, None)
    f = [i for i, name in enumerate(ids) if name in floating]
    r = [i for i, name in enumerate(ids) if name not in floating]
    try:
        # Use the general solve even when the ideal electrostatic operator is symmetric.
        with warnings.catch_warnings(), np.errstate(over='raise', invalid='raise', divide='raise'):
            warnings.simplefilter('error', LinAlgWarning)
            response = solve(matrix[np.ix_(f, f)], matrix[np.ix_(f, r)], assume_a='gen')
            effective = matrix[np.ix_(r, r)] - matrix[np.ix_(r, f)] @ response
            if not np.all(np.isfinite(effective)):
                raise FloatingPointError('nonfinite reduced capacitance')
    except (LinAlgError, LinAlgWarning, FloatingPointError) as exc:
        raise FasterCapError(f'Cannot impose zero charge on floating bodies {sorted(floating)}: {exc}') from exc
    reduced = _net_capacitance(effective, selected, [ids[i] for i in r], bodies, reference.reference_conductor)
    return PCBCapacitance(native, clamped, reduced)
