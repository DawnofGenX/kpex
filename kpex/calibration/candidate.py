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

"""Export one replayed rectangle decision in a standalone review catalog."""

from hashlib import sha256
from math import isfinite
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Tuple

from ..common.artifacts import artifact_path, read_message, sha256_file, validate_output_directory, write_message
from ..tech_catalog import ResolvedTechnology, load_technology_catalog, read_catalog_component
from ..tech_info import TechInfo
from .coefficient_bindings import read_targets, validate_coefficient_rows
from .production_comparison import compare_rectangles
from .rectangle_replay import replay_rectangle_fit
from .rectangle_report import RectangleFitFamily, RectangleReport
from .validation import CalibrationError
from kpex_protobuf.kpex.calibration.candidate_pb2 import (
    CalibrationRectangleCandidateReport, RectangleCapacitanceCoefficients,
)
from kpex_protobuf.kpex.calibration.overlap_fit_pb2 import CalibrationOverlapFitReport
from kpex_protobuf.kpex.calibration.substrate_fit_pb2 import CalibrationSubstrateFitReport
from kpex_protobuf.kpex.tech.process_parasitics_pb2 import CapacitanceInfo
from kpex_protobuf.kpex.tech.tech_catalog_pb2 import TechnologyCatalog, TechnologyDataset, TechnologyDatasetFile
from kpex_protobuf.kpex.tech.tech_selection_pb2 import TechnologySelectionRecord

_CANDIDATE_ID: str = 'calibration-rectangle-candidate'
_ATTOFARAD_IN_FARADS: float = 1e-18


def export_rectangle_candidate(base_catalog_path: Path, fit_path: Path, study_path: Path,
                               qualification_path: Path, output_dir: Path,
                               family: RectangleFitFamily) -> Tuple[Path, Path]:
    """Publish an opt-in review scenario reflecting a verified rectangle fit decision."""
    validate_output_directory(output_dir)
    output_dir = output_dir.parent.resolve() / output_dir.name
    base_catalog_path = base_catalog_path.resolve()
    verified = replay_rectangle_fit(fit_path, study_path, qualification_path, family)
    fit = verified.report
    evidence = verified.qualification
    base = load_technology_catalog(base_catalog_path, scenario_id='nominal')
    _verify_nominal_selection(base, fit)
    base_values, candidate_values, row_index = _resolve_values(base, fit)
    applying = fit.fit.status == fit.fit.ACCEPTED

    report = CalibrationRectangleCandidateReport(
        schema_version=1, target=fit.target, base=base.selection.to_proto(),
        base_coefficients=base_values, candidate_coefficients=candidate_values,
        fit_sha256=verified.fit_sha256, study_sha256=fit.study_sha256, qualification_sha256=fit.qualification_sha256,
        stabilized_case_ids=[case.case_id for case in evidence.report.cases],
        residual_budget_f=fit.residual_budget_f, condition_number=fit.fit.condition_number,
        replay_kpex_version=fit.kpex_version,
        decision=(CalibrationRectangleCandidateReport.APPLY_FITTED_COEFFICIENTS if applying
                  else CalibrationRectangleCandidateReport.RETAIN_BASE_COEFFICIENTS),
        retention_reasons=fit.fit.diagnostics,
    )
    bundle = output_dir / 'review'
    catalog_name = 'catalog.pb.json'
    report_name = 'rectangle-candidate.pb.json'
    with TemporaryDirectory(prefix='.kpex-candidate-', dir=output_dir.parent) as temp:
        staging = Path(temp) / bundle.name
        staging.mkdir()
        catalog_path = staging / catalog_name
        _stage_catalog(base_catalog_path, report, catalog_path, row_index)
        candidate = load_technology_catalog(catalog_path, scenario_id=_CANDIDATE_ID)
        report.candidate.CopyFrom(candidate.selection.to_proto())
        report.candidate.catalog_path = str(bundle / catalog_name)
        report.holdout_comparisons.extend(compare_rectangles(
            evidence, fit.target, TechInfo(base.tech, None, base.selection),
            TechInfo(candidate.tech, None, candidate.selection), Path(temp),
        ))
        write_message(staging / report_name, report)
        verified.verify_unchanged()
        output_dir.mkdir()
        try:
            staging.rename(bundle)
        except OSError:
            try:
                output_dir.rmdir()
            except OSError:
                pass
            raise
    return bundle / catalog_name, bundle / report_name


def _verify_nominal_selection(base: ResolvedTechnology, report: RectangleReport):
    base_selection = base.selection.to_proto()
    if not report.case_technologies:
        raise CalibrationError('Fit has no case technology selections')
    for case_id, technology in report.case_technologies.items():
        recorded = TechnologySelectionRecord()
        recorded.CopyFrom(technology.selection)
        # The stored catalog path is audit-only. All data identities must match.
        recorded.catalog_path = base_selection.catalog_path
        if (recorded != base_selection or technology.name != base.selection.technology_id
                or technology.resolved_technology_sha256 != base.selection.resolved_technology_sha256
                or technology.physical_stack_sha256 != base.selection.process_stack.sha256
                or report.physical_stack_sha256 != technology.physical_stack_sha256):
            raise CalibrationError(f"Case '{case_id}' does not match the base nominal technology selection")


def _to_attofarads(value: float) -> float:
    converted = value / _ATTOFARAD_IN_FARADS
    if not isfinite(converted) or converted < 0:
        raise CalibrationError('Fitted capacitance coefficient exceeds the nonnegative finite technology table range')
    return converted


def _resolve_values(base: ResolvedTechnology, fit: RectangleReport
                    ) -> Tuple[RectangleCapacitanceCoefficients, RectangleCapacitanceCoefficients, int]:
    bindings = read_targets([fit.target])
    row, = validate_coefficient_rows(TechInfo(base.tech, None, base.selection), bindings)
    tables = base.tech.process_parasitics.capacitance
    base_values = RectangleCapacitanceCoefficients()
    candidate_values = RectangleCapacitanceCoefficients()
    applying = fit.fit.status == fit.fit.ACCEPTED
    if isinstance(row, CapacitanceInfo.OverlapCapacitance) and isinstance(fit, CalibrationOverlapFitReport):
        row_index = tuple(tables.overlaps).index(row)
        base_values.overlap.area_capacitance_af_per_um2 = row.capacitance
        if applying:
            candidate_values.overlap.area_capacitance_af_per_um2 = _to_attofarads(fit.fit.area_coupling_f_per_um2)
    elif isinstance(row, CapacitanceInfo.SubstrateCapacitance) and isinstance(fit, CalibrationSubstrateFitReport):
        row_index = tuple(tables.substrates).index(row)
        base_values.substrate.area_capacitance_af_per_um2 = row.area_capacitance
        base_values.substrate.perimeter_capacitance_af_per_um = row.perimeter_capacitance
        if applying:
            candidate_values.substrate.area_capacitance_af_per_um2 = _to_attofarads(fit.fit.area_capacitance_f_per_um2)
            candidate_values.substrate.perimeter_capacitance_af_per_um = _to_attofarads(fit.fit.perimeter_capacitance_f_per_um)
    else:
        raise NotImplementedError(f'Rectangle candidate coefficients for {type(row).__name__} and {type(fit).__name__}')
    if not applying:
        candidate_values.CopyFrom(base_values)
    return base_values, candidate_values, row_index


def _stage_catalog(base_path: Path, report: CalibrationRectangleCandidateReport, candidate_path: Path,
                   row_index: int):
    # Check raw bytes against the already resolved source identity before using
    # their references. Resolve the copy below to verify referenced byte hashes.
    raw = base_path.read_bytes()
    if sha256(raw).hexdigest() != report.base.catalog_sha256:
        raise CalibrationError('Base catalog changed during candidate export')
    candidate_path.write_bytes(raw)
    catalog = read_message(candidate_path, TechnologyCatalog())
    if any(item.id == _CANDIDATE_ID for item in catalog.scenarios) or any(
            item.id == _CANDIDATE_ID and item.kind == TechnologyDatasetFile.CAPACITANCE
            for item in catalog.datasets):
        raise CalibrationError(f"Base catalog already defines candidate ID '{_CANDIDATE_ID}'")
    references = (catalog.shared, *(item.file for item in catalog.datasets))
    for reference in references:
        data = read_catalog_component(base_path.parent, reference)
        # Catalog paths always use POSIX separators, including on Windows.
        relative = PurePosixPath(reference.path).as_posix()
        destination = artifact_path(candidate_path.parent, relative, required=False)
        if destination == candidate_path:
            raise CalibrationError('A base catalog component conflicts with the exported catalog path')
        destination.parent.mkdir(exist_ok=True, parents=True)
        if destination.exists():
            if not destination.is_file() or sha256_file(destination) != reference.sha256:
                raise CalibrationError(f"Base component path '{relative}' conflicts in the review catalog")
        else:
            destination.write_bytes(data)
        reference.path = relative

    nominal, = (scenario for scenario in catalog.scenarios if scenario.id == 'nominal')
    scenario = catalog.scenarios.add()
    scenario.CopyFrom(nominal)
    scenario.id = _CANDIDATE_ID
    match report.decision:
        case CalibrationRectangleCandidateReport.APPLY_FITTED_COEFFICIENTS:
            _stage_capacitance_dataset(catalog, candidate_path.parent, nominal.capacitance, report, row_index)
            scenario.capacitance = _CANDIDATE_ID
            scenario.description = 'Review scenario with a replayed rectangle fit applied to one capacitance row'
        case CalibrationRectangleCandidateReport.RETAIN_BASE_COEFFICIENTS:
            scenario.description = 'Review scenario retaining nominal capacitance coefficients after fit rejection'
        case _:
            raise NotImplementedError(f'Publishing rectangle candidate decision {report.decision}')
    write_message(candidate_path, catalog, replace=True)


def _stage_capacitance_dataset(catalog: TechnologyCatalog, directory: Path, source_id: str,
                               report: CalibrationRectangleCandidateReport, row_index: int):
    source, = (item for item in catalog.datasets if item.kind == TechnologyDatasetFile.CAPACITANCE
               and item.id == source_id)
    dataset = read_message(artifact_path(directory, source.file.path), TechnologyDataset())
    dataset.id = _CANDIDATE_ID
    dataset.description = 'Review candidate derived from the nominal capacitance dataset and a replayed rectangle fit'
    tables = dataset.capacitance.capacitance
    coefficients = report.candidate_coefficients
    if coefficients.HasField('overlap'):
        tables.overlaps[row_index].capacitance = coefficients.overlap.area_capacitance_af_per_um2
    elif coefficients.HasField('substrate'):
        row = tables.substrates[row_index]
        row.area_capacitance = coefficients.substrate.area_capacitance_af_per_um2
        row.perimeter_capacitance = coefficients.substrate.perimeter_capacitance_af_per_um
    else:
        raise NotImplementedError('Rectangle candidate coefficient kind')

    provenance = dataset.provenance
    fit_source_id = f'rectangle-fit-{report.fit_sha256}'
    provenance.sources.add(id=fit_source_id, description='Replayed rectangle fit report',
                           uri=f'urn:sha256:{report.fit_sha256}', sha256=report.fit_sha256)
    provenance.assumptions.add(
        id=fit_source_id, description=f"Review coefficients for target '{report.target.id}'",
        reason='The other rows retain the authored base data revision; this replacement does not establish process qualification',
        source_ids=[fit_source_id],
    )

    relative = f'capacitance/{_CANDIDATE_ID}.pb.json'
    result = directory / relative
    result.parent.mkdir(exist_ok=True)
    write_message(result, dataset)
    reference = catalog.datasets.add(id=dataset.id, kind=TechnologyDatasetFile.CAPACITANCE).file
    reference.path = relative
    reference.sha256 = sha256_file(result)
