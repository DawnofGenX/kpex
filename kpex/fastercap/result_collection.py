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

"""Collect FasterCap electrical data without KLayout or solver execution."""

from dataclasses import dataclass
import ntpath
from pathlib import Path, PureWindowsPath
import re
from typing import Collection, Final, List, Optional, Pattern, Tuple, TYPE_CHECKING

from packaging.version import InvalidVersion, Version

from .fastercap_error import FasterCapError
from .fastercap_runner import _supports_numerical_report, fastercap_parse_capacitance_matrix
from ..common.artifacts import verify_artifacts
from ..common.capacitance_matrix import CapacitanceMatrix
from kpex_protobuf.kpex.result.capacitance_matrix_pb2 import (
    CapacitanceDerivation as Derivation, MaxwellCapacitanceMatrix as Matrix,
    ElectrostaticBoundaryConditions as Boundary,
)

if TYPE_CHECKING:
    from kpex_protobuf.kpex.result.artifact_pb2 import ArtifactReference
    from kpex_protobuf.kpex.result.solver_execution_pb2 import SolverExecution

# FasterCap labels each conductor of its input g<group>_<name>, the name as the input file gives it
NATIVE_LABEL: Final[Pattern[str]] = re.compile(r'g[0-9]+_(.+)')

# FasterCap computes in the micrometre coordinates of its input
SOURCE_VALUE_SCALE_TO_FARADS: Final[float] = 1e-6

# FasterCap's matrix is the charge on the panels of each conductor per excitation, without symmetrization
CAPACITANCE_DERIVATION: Final[int] = Derivation.SURFACE_CHARGE


@dataclass(frozen=True)
class _FasterCapSources:
    """Evidence from one execution, in the order used by layout and calibration."""

    log: 'ArtifactReference'
    report: Optional['ArtifactReference']

    @property
    def artifacts(self) -> Tuple['ArtifactReference', ...]:
        return (self.log,) if self.report is None else (self.log, self.report)

    @property
    def matrix_sha256(self) -> str:
        return (self.report if self.report is not None else self.log).sha256

    def collect(self, root: Path, execution: 'SolverExecution', version: str,
                primary_input: str, conductor_ids: Collection[str]) -> Matrix:
        """Collect from one successful execution, without looking up its executable or original directory."""
        from kpex_protobuf.kpex.result.solver_execution_pb2 import SolverExecution

        arguments = execution.arguments
        if (execution.status != SolverExecution.SUCCEEDED or not execution.HasField('return_code')
                or execution.return_code != 0 or len(arguments) < 2):
            raise FasterCapError('Expected a successful FasterCap execution with recorded arguments')
        try:
            supports_report = _supports_numerical_report(Version(version) if version else None)
        except InvalidVersion as exc:
            raise FasterCapError(f"Invalid recorded FasterCap version '{version}'") from exc
        # Only the recorded input may be relative. FasterCap needs literal
        # quotes around that argument if the path contains whitespace.
        expected_input = arguments[-1]
        if expected_input.startswith('"') and expected_input.endswith('"'):
            expected_input = expected_input[1:-1]
        input_root = _recorded_root(expected_input, primary_input)
        requested = [arg.removeprefix('--report=') for arg in arguments[1:-1] if arg.startswith('--report=')]
        if supports_report != (self.report is not None) or len(requested) != int(supports_report):
            raise FasterCapError('Numerical report does not match the recorded FasterCap command and version')
        if self.report is not None:
            report_root = _recorded_root(requested[0], self.report.path)
            if report_root is None or (input_root is not None and input_root != report_root):
                raise FasterCapError('Numerical report and solver input disagree on the original run directory')

        paths = verify_artifacts(root, self.artifacts)
        native = collect_native_fastercap_matrix(
            paths[0], conductor_ids, numerical_report=paths[1] if self.report is not None else None,
            expected_input=expected_input, expected_version=version, _source_sha256=self.matrix_sha256)
        verify_artifacts(root, self.artifacts)
        return native


def _recorded_root(argument: str, relative: str) -> Optional[Tuple[str, ...]]:
    """Compare original command paths lexically. Never open them on the collecting machine."""
    # Split either platform's separators. Tuple comparison preserves case.
    path = PureWindowsPath(ntpath.normpath(argument))
    expected = PureWindowsPath(relative).parts
    if path.root:
        if expected and path.parts[-len(expected):] == expected:
            return path.parts[:-len(expected)]
    else:
        # The command's cwd is not recorded. It can be inside or above the
        # artifact root, so only the common suffix can be checked.
        parts = tuple(part for part in path.parts if part != '..')
        count = min(len(parts), len(expected))
        if count and parts[-count:] == expected[-count:]:
            return None
    raise FasterCapError(f"Recorded FasterCap input or report '{argument}' does not name '{relative}'")


def native_fastercap_matrix(parsed: CapacitanceMatrix, conductor_ids: Collection[str]) -> Matrix:
    """
    The matrix of all conductors as FasterCap computed it: values, signs and native order unaltered

    :param parsed: of the numerical report or the log, in farads, with the native labels
    :param conductor_ids: the conductors of the solver input, exactly those that the labels name
    """
    names = []
    for label in parsed.conductor_names:
        match = NATIVE_LABEL.fullmatch(label)
        if match is None:
            raise FasterCapError(f"Cannot map native conductor label '{label}'")
        names.append(match.group(1))
    if len(set(names)) != len(names):
        raise FasterCapError('Native matrix repeats a conductor')
    expected = set(conductor_ids)
    if len(expected) != len(conductor_ids):
        raise FasterCapError('Solver input repeats a conductor')
    unknown = sorted(set(names) - expected)
    if unknown:
        raise FasterCapError(f'Native matrix has conductors that the solver input has not: {unknown}')
    missing = sorted(expected - set(names))
    if missing:
        raise FasterCapError(f'Native matrix lacks conductors of the solver input: {missing}')
    native = Matrix(unit=Matrix.FARAD, conductor_ids=names, native_labels=parsed.conductor_names,
                    conductor_selection=Matrix.ALL_CONDUCTORS,
                    source_value_scale_to_farads=SOURCE_VALUE_SCALE_TO_FARADS,
                    index_convention=Matrix.EXCITATION_ROWS)
    native.boundary_conditions.outer_boundary = Boundary.OPEN_DOMAIN
    for row in parsed.rows:
        native.rows.add(values=row)
    return native


def collect_native_fastercap_matrix(log: Path, conductor_ids: Collection[str], *,
                                    numerical_report: Optional[Path] = None,
                                    expected_input: Optional[str] = None,
                                    expected_version: Optional[str] = None,
                                    _source_sha256: Optional[str] = None) -> Matrix:
    """
    The matrix of all conductors of a completed run (see native_fastercap_matrix),
    of the numerical report if requested, which a run with a log only can't fall back from

    :param conductor_ids: the conductors of the solver input
    :param expected_input: the input file the report must name
    :param expected_version: the FasterCap version the report must name
    """
    if numerical_report is None:
        parsed = fastercap_parse_capacitance_matrix(str(log), _sha256=_source_sha256)
    else:
        from .numerical_report import read_numerical_report
        parsed = read_numerical_report(numerical_report, expected_input=expected_input,
                                       expected_version=expected_version, _sha256=_source_sha256)
    return native_fastercap_matrix(parsed, conductor_ids)


def collect_fastercap_matrix(log: Path, signals: List[str], ground: str, *,
                             numerical_report: Optional[Path] = None,
                             expected_input: Optional[str] = None,
                             expected_version: Optional[str] = None,
                             _source_sha256: Optional[str] = None) -> Tuple[Matrix, Matrix]:
    """
    :return: the native matrix of the signals and the finite ground, exactly those,
             and the principal submatrix of the signals with the ground held at zero
    """
    conductors = _measured_conductors(signals, ground)
    native = collect_native_fastercap_matrix(log, conductors, numerical_report=numerical_report,
                                             expected_input=expected_input, expected_version=expected_version,
                                             _source_sha256=_source_sha256)
    return native, _grounded_matrix(native, signals, ground)


def _measured_conductors(signals: List[str], ground: str) -> List[str]:
    if not signals or not all(signals) or len(set(signals)) != len(signals) or ground in signals or not ground:
        raise FasterCapError('Measured conductors and ground must be distinct nonempty identities')
    return [*signals, ground]


def _grounded_matrix(native: Matrix, signals: List[str], ground: str) -> Matrix:
    names = list(native.conductor_ids)
    measured = Matrix(unit=Matrix.FARAD, conductor_ids=signals,
                      conductor_selection=Matrix.GROUNDED_PRINCIPAL_SUBMATRIX,
                      grounded_conductor_ids=[ground], index_convention=Matrix.EXCITATION_ROWS)
    measured.boundary_conditions.CopyFrom(native.boundary_conditions)
    positions = [names.index(name) for name in signals]
    for i in positions:
        measured.rows.add(values=[native.rows[i].values[j] for j in positions])
    return measured
