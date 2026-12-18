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

"""FasterCap controls, result provenance and refinement semantics for calibration."""

from copy import deepcopy
from pathlib import Path
import re
from typing import Dict, List, Optional, Sequence, Tuple

from google.protobuf.any_pb2 import Any
from google.protobuf.message import DecodeError
from packaging.version import InvalidVersion, Version

from ..plugin_api.v1.calibration import RefinementControls
from ..plugin.calibration_registry import FASTERCAP_BACKEND_NAME
from ..calibration.validation import CalibrationError
from ..tool_version_constraints import Tool, effective_version_range
from .fastercap_error import FasterCapError
from .fastercap_runner import _solver_text
from .result_collection import (CAPACITANCE_DERIVATION, _FasterCapSources, _grounded_matrix, _input_path,
                                _measured_conductors)
from ..calibration.run_artifacts import output_for_role
from ..common.artifacts import artifact_path
from ..common.capacitance_evaluation import select_evaluation
from kpex_protobuf.kpex.result.solver_execution_pb2 import SolverArtifactRole as Role
from kpex_protobuf.kpex.calibration.preparation_pb2 import CalibrationCase
from kpex_protobuf.kpex.calibration.solving_pb2 import (
    CalibrationCaseResult, CalibrationRunCase, CalibrationRunCheckpoint, CalibrationRunManifest,
    CalibrationSolveOptions,
)
from kpex_protobuf.kpex.calibration.qualification_pb2 import (
    CalibrationRefinementAxis as Axis, CalibrationRefinementLevel,
)
from kpex_protobuf.kpex.fastercap.calibration_pb2 import CalibrationControls, CalibrationStatistics
from kpex_protobuf.kpex.pex25d.pex25d_scene_pb2 import PEX25DScene
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..calibration.qualification_evidence import QualificationMeasurement
    from ..calibration.execution_options import SolveOptions
    from .calibration_execution import FasterCapSolveOptions
    from kpex_protobuf.kpex.result.capacitance_matrix_pb2 import MaxwellCapacitanceMatrix
    from kpex_protobuf.kpex.result.solver_execution_pb2 import SolverIdentity


def controls_message(payload: Any) -> CalibrationControls:
    message = CalibrationControls()
    try:
        if not payload.Unpack(message):
            raise CalibrationError('FasterCap run requires typed CalibrationControls')
    except DecodeError as exc:
        raise CalibrationError('Invalid FasterCap CalibrationControls payload') from exc
    return message


def statistics_message(payload: Any) -> CalibrationStatistics:
    message = CalibrationStatistics()
    if not payload.type_url and not payload.value:
        return message
    try:
        if not payload.Unpack(message):
            raise CalibrationError('FasterCap result requires typed CalibrationStatistics')
    except DecodeError as exc:
        raise CalibrationError('Invalid FasterCap CalibrationStatistics payload') from exc
    return message


def read_native_statistics(log: Path) -> Dict[str, Optional[int]]:
    """Read only the final matrix's statistics block; missing or ambiguous counts stay unknown."""
    return _native_statistics(log.read_text(encoding='utf-8', errors='replace').splitlines())


def _native_statistics(lines: List[str]) -> Dict[str, Optional[int]]:
    fields = {
        'input_panels': ('Number of input panels to solver engine:', r'Number of input panels to solver engine: (\d+)'),
        'refined_panels': ('Number of panels after refinement:', r'Number of panels after refinement: (\d+)'),
        'potential_estimates': ('Number of potential estimates:', r'Number of potential estimates: (\d+)'),
        'links': ('Number of links:', r'Number of links: (\d+)(?: \(.*\))?'),
    }
    unknown = {name: None for name in fields}
    matrices = [index for index, line in enumerate(lines) if line.strip() == 'Capacitance matrix is:']
    if not matrices:
        return unknown
    tail = lines[matrices[-1] + 1:]
    # A later unfinished adaptive iteration must not contribute statistics to an earlier matrix.
    for index, line in enumerate(tail):
        if line.startswith('Iteration number #'):
            tail = tail[:index]
            break
    blocks = [index for index, line in enumerate(tail) if line.strip() == 'Solve statistics:']
    if len(blocks) != 1:
        return unknown
    block = tail[blocks[0] + 1:]
    for name, (prefix, pattern) in fields.items():
        candidates = [line.strip() for line in block if line.strip().startswith(prefix)]
        if len(candidates) == 1:
            match = re.fullmatch(pattern, candidates[0])
            if match:
                try:
                    unknown[name] = int(match.group(1))
                except ValueError:
                    pass  # Oversized or malformed native counts are unknown, not fabricated
    return unknown


def _statistics(lines: List[str]) -> CalibrationStatistics:
    result = CalibrationStatistics()
    for name, value in _native_statistics(lines).items():
        if value is not None and value <= 2**64 - 1:
            setattr(result, name, value)
    return result


def _log_lines(root: Path, checkpoint: CalibrationRunCheckpoint) -> List[str]:
    path = artifact_path(root, checkpoint.log.path)
    return _solver_text(path, checkpoint.log.sha256, errors='replace').splitlines()


def _collect_measurement(case: CalibrationRunCase, checkpoint: CalibrationRunCheckpoint,
                         pattern: CalibrationCase, root: Path, solver: 'SolverIdentity', options: 'FasterCapSolveOptions'
                         ) -> Tuple[_FasterCapSources, 'MaxwellCapacitanceMatrix', 'MaxwellCapacitanceMatrix']:
    from .calibration_execution import _calibration_command

    specification = output_for_role(case, Role.NUMERICAL_REPORT)
    report = None
    if specification is not None:
        report = next((item.artifact for item in checkpoint.outputs
                       if item.artifact.path == specification.path and item.role == specification.role), None)
        if report is None:
            raise FasterCapError('Requested numerical report is missing')
    arguments = checkpoint.execution.arguments
    if len(arguments) < 2:
        raise FasterCapError('Missing recorded FasterCap command')
    requested = arguments[-2].removeprefix('--report=') if arguments[-2].startswith('--report=') else None
    expected = _calibration_command(solver, _input_path(arguments[-1]), requested, options)
    if (not solver.executable_path or arguments[0] != solver.executable_path or len(arguments) != len(expected)
            or arguments[-1] != expected[-1]
            or not all(_same_argument(actual, saved) for actual, saved in zip(arguments[1:-1], expected[1:-1]))):
        raise FasterCapError('Recorded FasterCap command differs from the solver or numerical controls')
    sources = _FasterCapSources(checkpoint.log, report)
    signals = list(pattern.measurement.conductor_order)
    ground = pattern.measurement.reference.profile
    conductors = _measured_conductors(signals, ground)
    native = sources.collect(root, checkpoint.execution, solver, case.primary_input_path, conductors, calibration=True)
    return sources, native, _grounded_matrix(native, signals, ground)


def _same_argument(actual: str, expected: str) -> bool:
    if actual == expected:
        return True
    # A Python integer can reappear as 1.0 or 1e+16 after a protobuf
    # double round trip. Render the exact integer of the recovered value.
    # Parsing the recorded argument as a float could round a neighbour to it.
    if not expected.startswith(('-a', '-m', '-t', '-d')) or not expected[2:3].isdigit():
        return False
    value = float(expected[2:])
    return value.is_integer() and actual == f'{expected[:2]}{int(value)}'


class FasterCapCalibrationBackend:
    def __init__(self):
        self._run: Optional[Tuple['SolverIdentity', 'FasterCapSolveOptions']] = None

    @classmethod
    def solver_name(cls) -> str:
        return FASTERCAP_BACKEND_NAME

    def default_executable(self) -> str:
        return 'FasterCap'

    def default_options(self) -> 'FasterCapSolveOptions':
        from .calibration_execution import FasterCapSolveOptions
        return FasterCapSolveOptions()

    def options_message(self, options: 'SolveOptions') -> CalibrationSolveOptions:
        from .calibration_execution import FasterCapSolveOptions, options_message
        if not isinstance(options, FasterCapSolveOptions):
            raise CalibrationError('FasterCap requires FasterCapSolveOptions')
        return options_message(options)

    def options_from_message(self, options: CalibrationSolveOptions) -> 'SolveOptions':
        from .calibration_execution import validate_options_message
        return validate_options_message(options)

    def solver_identity(self, executable: str) -> 'SolverIdentity':
        from .calibration_execution import solver_identity
        return solver_identity(executable)

    def prepare_case(self, scene: PEX25DScene, directory: Path, options: 'FasterCapSolveOptions',
                     solver: 'SolverIdentity', case: CalibrationRunCase) -> Tuple[List[Path], Path]:
        from .calibration_execution import export_inputs
        from .fastercap_runner import _supports_numerical_report
        inputs = export_inputs(scene, directory, options)
        primary = next(path for path in inputs if path.suffix == '.lst')
        if _supports_numerical_report(Version(solver.version)):
            case.outputs.add(path=f'cases/{case.case_id}/numerical-report.json', role=Role.NUMERICAL_REPORT, required=True)
        return inputs, primary

    def execution_arguments(self, case: CalibrationRunCase, solver: 'SolverIdentity', root: Path,
                            options: 'FasterCapSolveOptions') -> Tuple[str, ...]:
        from .calibration_execution import execution_arguments
        return execution_arguments(case, solver, root, options)

    @classmethod
    def required_refinement_axes(cls) -> Tuple[int, ...]:
        return (Axis.LINEAR_SOLVER_TOLERANCE, Axis.INITIAL_MESH_MAX_AREA, Axis.DOMAIN_MARGIN)

    @classmethod
    def supported_refinement_axes(cls) -> Tuple[int, ...]:
        return (*cls.required_refinement_axes(), Axis.ADAPTIVE_MESH_REFINEMENT)

    def validate_run(self, manifest: CalibrationRunManifest, *, qualification: bool):
        from .calibration_execution import validate_options_message

        self._run = None
        if manifest.solver.name != self.solver_name():
            raise CalibrationError('FasterCap backend received a different solver identity')
        options = validate_options_message(manifest.options)
        if qualification:
            try:
                version = Version(manifest.solver.version)
            except InvalidVersion as exc:
                raise CalibrationError(f"Invalid recorded FasterCap version '{manifest.solver.version}'") from exc
            supported = effective_version_range(Tool.FASTERCAP)
            if version not in supported:
                raise CalibrationError(f'Qualification requires FasterCap {supported}; the saved run used {version}')

        self._run = deepcopy(manifest.solver), options

    def _validated_run(self, version: str) -> Tuple['SolverIdentity', 'FasterCapSolveOptions']:
        if self._run is None or self._run[0].version != version:
            raise CalibrationError('FasterCap collection requires a matching validated run')
        return self._run

    def collect_result(self, case: CalibrationRunCase, checkpoint: CalibrationRunCheckpoint,
                       pattern: CalibrationCase, root: Path, version: str,
                       record: CalibrationCaseResult):
        lines = _log_lines(root, checkpoint)
        try:
            sources, native, measured = _collect_measurement(
                case, checkpoint, pattern, root, *self._validated_run(version))
            evaluation = record.evaluations.add(derivation=CAPACITANCE_DERIVATION,
                                                native_matrix=native, measured_matrix=measured)
            evaluation.source_artifacts.extend(sources.artifacts)
            record.primary_derivation = CAPACITANCE_DERIVATION
            record.status = CalibrationCaseResult.COLLECTED
        except FasterCapError as exc:
            record.status = CalibrationCaseResult.INVALID_RESULT
            record.diagnostics.append(str(exc))
        statistics = _statistics(lines)
        if statistics.ListFields():
            record.solver_statistics.Pack(statistics)
        for line in lines:
            if re.match(r'^\s*(Warning|Error):', line, flags=re.IGNORECASE):
                record.diagnostics.append(line)

    def verify_result(self, case: CalibrationRunCase, checkpoint: CalibrationRunCheckpoint,
                      pattern: CalibrationCase, root: Path, record: CalibrationCaseResult, version: str):
        specification = output_for_role(case, Role.NUMERICAL_REPORT)
        if specification is None or not any(item.artifact.path == specification.path for item in checkpoint.outputs):
            raise CalibrationError('Qualification requires the full-precision numerical report')
        try:
            sources, native, measured = _collect_measurement(
                case, checkpoint, pattern, root, *self._validated_run(version))
        except FasterCapError as exc:
            raise CalibrationError(f"Cannot verify collected matrix for '{record.case_id}': {exc}") from exc
        statistics = statistics_message(record.solver_statistics)
        actual = _statistics(_log_lines(root, checkpoint))
        for field in statistics.DESCRIPTOR.fields:
            if (statistics.HasField(field.name) != actual.HasField(field.name)
                    or getattr(statistics, field.name) != getattr(actual, field.name)):
                raise CalibrationError(f"Collected {field.name} for '{record.case_id}' differs from the saved log")
        try:
            evaluation = select_evaluation(record.evaluations, record.primary_derivation)
        except ValueError as exc:
            raise CalibrationError(f"Invalid capacitance evaluation for '{record.case_id}': {exc}") from exc
        if (len(record.evaluations) != 1 or record.primary_derivation != CAPACITANCE_DERIVATION
                or tuple(evaluation.source_artifacts) != sources.artifacts
                or evaluation.native_matrix != native or evaluation.measured_matrix != measured):
            raise CalibrationError(f"Collected matrix for '{record.case_id}' differs from the native report")

    def refinement_controls(self, measurement: 'QualificationMeasurement', axis: int) -> RefinementControls:
        fixed = CalibrationSolveOptions()
        fixed.CopyFrom(measurement.run.manifest.options)
        fixed.ClearField('jobs')
        fixed.ClearField('solver_timeout_seconds')
        scene = PEX25DScene()
        scene.CopyFrom(measurement.scene)
        controls = controls_message(fixed.solver_controls)
        independent = not controls.HasField('automatic_tolerance')
        match axis:
            case Axis.LINEAR_SOLVER_TOLERANCE:
                value = controls.gmres_tolerance
                controls.ClearField('gmres_tolerance')
            case Axis.INITIAL_MESH_MAX_AREA:
                value = controls.mesh_max_area_um2
                controls.ClearField('mesh_max_area_um2')
            case Axis.ADAPTIVE_MESH_REFINEMENT:
                value = controls.mesh_refinement
                controls.ClearField('mesh_refinement')
            case Axis.DOMAIN_MARGIN:
                value = measurement.run.preparation.domain_margin_grid
                scene.domain.ClearField('box')
                scene.domain.ClearField('applied_margin')
            case _:
                raise NotImplementedError(f'FasterCap calibration refinement axis {axis}')
        fixed.solver_controls.Pack(controls)
        return RefinementControls(value, fixed, scene, independent)

    @classmethod
    def refinement_statistics(cls, record: CalibrationCaseResult) -> Any:
        # Report only the statistics used to qualify refinement. Preserve native
        # performance counters in the collection rather than duplicating them.
        statistics = statistics_message(record.solver_statistics)
        statistics.ClearField('potential_estimates')
        statistics.ClearField('links')
        payload = Any()
        if statistics.ListFields():
            payload.Pack(statistics)
        return payload

    @classmethod
    def refinement_inputs(cls, measurement: 'QualificationMeasurement', axis: int) -> Tuple[Tuple[str, str], ...]:
        return measurement.solver_inputs if axis in (Axis.LINEAR_SOLVER_TOLERANCE, Axis.ADAPTIVE_MESH_REFINEMENT) else ()

    @classmethod
    def refinement_diagnostics(cls, axis: int, levels: Sequence[CalibrationRefinementLevel]) -> List[str]:
        messages = []
        values = [level.parameter_value for level in levels]
        increasing = axis == Axis.DOMAIN_MARGIN
        if any(value <= 0 for value in values) or any(
                not (left < right if increasing else left > right) for left, right in zip(values, values[1:])):
            messages.append('Refinement controls must be positive and strictly ordered from coarse to fine')
        if axis in (Axis.INITIAL_MESH_MAX_AREA, Axis.ADAPTIVE_MESH_REFINEMENT):
            initial = axis == Axis.INITIAL_MESH_MAX_AREA
            statistics = [statistics_message(level.solver_statistics) for level in levels]
            counts = [value.input_panels if initial else value.refined_panels for value in statistics]
            if not all(counts) or any(left >= right for left, right in zip(counts, counts[1:])):
                kind = 'input' if initial else 'adaptive'
                messages.append(f'Observed {kind} panel counts must be present and strictly increase')
        return messages
