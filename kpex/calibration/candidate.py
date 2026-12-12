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

"""Assemble replayed fit decisions in a standalone review catalog."""

from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Dict, List, Set, Tuple

from ..common.artifacts import (
    artifact_path, read_message, sha256_file, validate_output_directory, verify_artifacts, write_message,
)
from ..tech_catalog import ResolvedTechnology, load_technology_catalog, read_catalog_component
from ..tech_info import TechInfo
from ..version import __version__
from .coefficient_bindings import (
    CalibrationCoefficientKind, CoefficientRow, read_fixed_inputs, read_targets, validate_coefficient_rows,
)
from .production_comparison import compare_production
from .fit_replay import FitReport, VerifiedFit, replay_fit
from .validation import CalibrationError
from kpex_protobuf.kpex.calibration.candidate_pb2 import (
    CalibrationCandidateFit, CalibrationCandidateFitInput, CalibrationCandidateReport, CalibrationCandidateRow,
    CalibrationCandidateSpecification, CandidateCapacitanceCoefficients,
)
from kpex_protobuf.kpex.calibration.coefficients_pb2 import CalibrationTarget
from kpex_protobuf.kpex.calibration.fringe_fit_pb2 import CalibrationFringeFitReport
from kpex_protobuf.kpex.calibration.patterns_pb2 import VALIDATION
from kpex_protobuf.kpex.calibration.sidewall_fit_pb2 import CalibrationSidewallFitReport
from kpex_protobuf.kpex.calibration.overlap_fit_pb2 import CalibrationOverlapFitReport
from kpex_protobuf.kpex.calibration.solving_pb2 import CalibrationCollection
from kpex_protobuf.kpex.calibration.substrate_fit_pb2 import CalibrationSubstrateFitReport
from kpex_protobuf.kpex.tech.process_parasitics_pb2 import CapacitanceInfo
from kpex_protobuf.kpex.tech.tech_catalog_pb2 import TechnologyCatalog, TechnologyDataset, TechnologyDatasetFile
from kpex_protobuf.kpex.tech.tech_selection_pb2 import TechnologySelectionRecord

_CANDIDATE_ID: str = 'calibration-candidate'
_ATTOFARAD_IN_FARADS: float = 1e-18


@dataclass(frozen=True)
class _FitDecision:
    fit: CalibrationCandidateFit
    row_indices: Tuple[int, ...]
    study_path: Path
    verified: VerifiedFit


def _fit_inputs(directory: Path, entry: CalibrationCandidateFitInput
                ) -> Tuple[FitReport, Path, Path, Path]:
    # The arm selects the report type. External paths are resolved relative
    # to the specification, which may sit outside a solver study directory.
    match entry.WhichOneof('fit'):
        case 'overlap_fit_path':
            prototype, fit = CalibrationOverlapFitReport(), entry.overlap_fit_path
        case 'substrate_fit_path':
            prototype, fit = CalibrationSubstrateFitReport(), entry.substrate_fit_path
        case 'sidewall_fit_path':
            prototype, fit = CalibrationSidewallFitReport(), entry.sidewall_fit_path
        case 'fringe_fit_path':
            prototype, fit = CalibrationFringeFitReport(), entry.fringe_fit_path
        case _:
            raise CalibrationError('Each candidate fit input requires one overlap, substrate, sidewall or fringe report')
    paths = (fit, entry.study_path, entry.qualification_path)
    if any(not value.strip() or '\x00' in value for value in paths):
        raise CalibrationError('Each candidate fit input requires fit, study and qualification paths without NULs')
    return prototype, directory / fit, directory / entry.study_path, directory / entry.qualification_path


def export_candidate(specification_path: Path, base_catalog_path: Path, output_dir: Path) -> Tuple[Path, Path]:
    """Publish an opt-in review scenario assembled from verified fit decisions."""
    validate_output_directory(output_dir)
    output_dir = output_dir.parent.resolve() / output_dir.name
    specification_path = specification_path.absolute()
    specification_digest = sha256_file(specification_path)
    specification = read_message(specification_path, CalibrationCandidateSpecification())
    if specification.schema_version != 1 or not specification.fits:
        raise CalibrationError('Expected a schema version 1 candidate specification with at least one fit input')
    inputs = [_fit_inputs(specification_path.parent, entry) for entry in specification.fits]

    base_catalog_path = base_catalog_path.resolve()
    base = load_technology_catalog(base_catalog_path, scenario_id='nominal')
    base_technology = TechInfo(base.tech, None, base.selection)
    report = CalibrationCandidateReport(
        schema_version=1, specification_sha256=specification_digest, base=base.selection.to_proto(),
        replay_kpex_version=__version__,
    )
    decisions: List[_FitDecision] = []
    assigned: Dict[Tuple[CalibrationCoefficientKind, Tuple[str, ...]], str] = {}
    for entry, (prototype, fit_path, study_path, qualification_path) in zip(specification.fits, inputs, strict=True):
        verified = replay_fit(fit_path, study_path, qualification_path, prototype)
        fit = verified.report
        targets = ((fit.edge_to_receiver_target, fit.receiver_to_edge_target)
                   if isinstance(fit, CalibrationFringeFitReport) else (fit.target,))
        _verify_nominal_selection(base, fit, targets)
        bindings = read_targets(targets)
        rows = validate_coefficient_rows(base_technology, bindings)
        for binding in bindings:
            if binding.row_key in assigned:
                raise CalibrationError(f"Candidate targets '{assigned[binding.row_key]}' and '{binding.binding_id}' "
                                       'assign the same canonical capacitance row')
            assigned[binding.row_key] = binding.binding_id
        resolved = [_resolve_values(base_technology, fit, target, row)
                    for target, row in zip(targets, rows, strict=True)]
        applying = fit.fit.status == fit.fit.ACCEPTED
        result = report.fits.add(
            input=entry, rows=[row for row, _ in resolved],
            fit_sha256=verified.fit_sha256, study_sha256=fit.study_sha256,
            qualification_sha256=fit.qualification_sha256,
            stabilized_case_ids=[case.case_id for case in verified.qualification.report.cases],
            residual_budget_f=fit.residual_budget_f, condition_number=fit.fit.condition_number,
            decision=(CalibrationCandidateFit.APPLY_FITTED_COEFFICIENTS if applying
                      else CalibrationCandidateFit.RETAIN_BASE_COEFFICIENTS),
        )
        if not applying:
            result.retention_reasons.extend(fit.fit.diagnostics)
        if isinstance(fit, CalibrationSidewallFitReport):
            result.sidewall.width_um = fit.width_um
            result.sidewall.validation_gaps_um.extend(fit.validation_gaps_um)
        elif isinstance(fit, CalibrationFringeFitReport):
            result.fringe.fixed_overlap_input.CopyFrom(fit.fixed_overlap_input)
            result.fringe.overlap_coefficient_f_per_um2 = fit.overlap_coefficient_f_per_um2
            result.fringe.validation_offsets_um.extend(fit.validation_offsets_um)
        decisions.append(_FitDecision(result, tuple(index for _, index in resolved), study_path, verified))

    bundle = output_dir / 'review'
    catalog_name = 'catalog.pb.json'
    report_name = 'candidate.pb.json'
    with TemporaryDirectory(prefix='.kpex-candidate-', dir=output_dir.parent) as temp:
        staging = Path(temp) / bundle.name
        staging.mkdir()
        catalog_path = staging / catalog_name
        _stage_catalog(base_catalog_path, report.base.catalog_sha256, catalog_path, decisions)
        candidate = load_technology_catalog(catalog_path, scenario_id=_CANDIDATE_ID)
        candidate_technology = TechInfo(candidate.tech, None, candidate.selection)
        report.candidate.CopyFrom(candidate.selection.to_proto())
        report.candidate.catalog_path = str(bundle / catalog_name)
        for decision in decisions:
            fit = decision.verified.report
            if isinstance(fit, CalibrationFringeFitReport) and fit.fit.status == fit.fit.ACCEPTED:
                _verify_fixed_overlap(candidate_technology, fit)
            decision.fit.holdout_comparisons.extend(compare_production(
                decision.verified.qualification, base_technology, candidate_technology, Path(temp),
                _held_out_sections(fit),
            ))
        write_message(staging / report_name, report)
        _verify_evidence_unchanged(decisions)
        if sha256_file(specification_path) != specification_digest:
            raise CalibrationError('Candidate specification changed during export')
        if sha256_file(base_catalog_path) != report.base.catalog_sha256:
            raise CalibrationError('Base catalog changed during candidate export')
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


def _held_out_sections(fit: FitReport) -> Set[str]:
    if isinstance(fit, CalibrationSidewallFitReport):
        return {sample.case_id for sample in fit.fit.validation_samples if sample.gap_role == VALIDATION}
    if isinstance(fit, CalibrationFringeFitReport):
        return {sample.case_id for sample in fit.fit.validation_samples if sample.cross_section_role == VALIDATION}
    if isinstance(fit, (CalibrationSubstrateFitReport, CalibrationOverlapFitReport)):
        return set()
    raise NotImplementedError(f'Holdout selection for {type(fit).__name__}')


def _verify_fixed_overlap(candidate: TechInfo, fit: CalibrationFringeFitReport):
    # The overlap enters both the subtracted area term and the fringe integral.
    # Check the final dataset so declaration order cannot hide a changed row.
    bindings = read_fixed_inputs([fit.fixed_overlap_input])
    overlap, = validate_coefficient_rows(candidate, bindings)
    if overlap.capacitance * _ATTOFARAD_IN_FARADS != fit.overlap_coefficient_f_per_um2:
        raise CalibrationError(f"Fixed overlap '{fit.fixed_overlap_input.id}' differs in the candidate. "
                               f"Repeat the fringe fit for '{fit.edge_to_receiver_target.id}' and "
                               f"'{fit.receiver_to_edge_target.id}' with the proposed overlap coefficient")


def _verify_evidence_unchanged(decisions: List[_FitDecision]):
    # Recheck the transitive artifacts as well as the three root digests
    # before publication. Shared collections only need their bytes read once.
    checked: Set[Tuple[Path, str]] = set()
    for decision in decisions:
        study = decision.verified.qualification.report.study
        for item in study.collections:
            collection = item.collection
            path = artifact_path(decision.study_path.parent, collection.path)
            key = path, collection.sha256
            if key in checked:
                continue
            if sha256_file(path) != collection.sha256:
                raise CalibrationError(f"Collection '{path}' changed during candidate export")
            saved = read_message(path, CalibrationCollection())
            verify_artifacts(path.parent, saved.artifacts)
            if sha256_file(path) != collection.sha256:
                raise CalibrationError(f"Collection '{path}' changed during candidate export")
            checked.add(key)
    for decision in decisions:
        decision.verified.verify_unchanged()


def _verify_nominal_selection(base: ResolvedTechnology, report: FitReport, targets: Tuple[CalibrationTarget, ...]):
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
            names = ', '.join(target.id for target in targets)
            raise CalibrationError(f"Case '{case_id}' for target '{names}' "
                                   'does not match the base nominal technology selection')


def _to_attofarads(value: float) -> float:
    converted = value / _ATTOFARAD_IN_FARADS
    if not isfinite(converted) or converted < 0:
        raise CalibrationError('Fitted capacitance coefficient exceeds the nonnegative finite technology table range')
    return converted


def _resolve_values(base: TechInfo, fit: FitReport, target: CalibrationTarget, row: CoefficientRow
                    ) -> Tuple[CalibrationCandidateRow, int]:
    tables = base.tech.process_parasitics.capacitance
    review = CalibrationCandidateRow(target=target)
    base_values = review.base_coefficients
    candidate_values = review.candidate_coefficients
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
    elif isinstance(row, CapacitanceInfo.SidewallCapacitance) and isinstance(fit, CalibrationSidewallFitReport):
        row_index = tuple(tables.sidewalls).index(row)
        base_values.sidewall.coefficient_af = row.capacitance
        base_values.sidewall.separation_offset_um = row.offset
        if applying:
            candidate_values.sidewall.coefficient_af = _to_attofarads(fit.fit.coefficient_f)
            candidate_values.sidewall.separation_offset_um = fit.fit.separation_offset_um
    elif isinstance(row, CapacitanceInfo.SideOverlapCapacitance) and isinstance(fit, CalibrationFringeFitReport):
        row_index = tuple(tables.sideoverlaps).index(row)
        base_values.sideoverlap.capacitance_af_per_um = row.capacitance
        if applying:
            coefficient = (fit.fit.edge_to_receiver_coefficient_f_per_um if target == fit.edge_to_receiver_target
                           else fit.fit.receiver_to_edge_coefficient_f_per_um)
            candidate_values.sideoverlap.capacitance_af_per_um = _to_attofarads(coefficient)
    else:
        raise NotImplementedError(f'Candidate coefficients for {type(row).__name__} and {type(fit).__name__}')
    if not applying:
        candidate_values.CopyFrom(base_values)
    return review, row_index


def _stage_catalog(base_path: Path, catalog_sha256: str, candidate_path: Path,
                   decisions: List[_FitDecision]):
    # Check raw bytes against the already resolved source identity before using
    # their references. Resolve the copy below to verify referenced byte hashes.
    raw = base_path.read_bytes()
    if sha256(raw).hexdigest() != catalog_sha256:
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
    applied = [decision for decision in decisions
               if decision.fit.decision == CalibrationCandidateFit.APPLY_FITTED_COEFFICIENTS]
    if applied:
        _stage_capacitance_dataset(catalog, candidate_path.parent, nominal.capacitance, applied)
        scenario.capacitance = _CANDIDATE_ID
        scenario.description = 'Review scenario assembled from replayed calibration fits'
    else:
        scenario.description = 'Review scenario retaining nominal capacitance coefficients after fit rejection'
    write_message(candidate_path, catalog, replace=True)


def _apply_coefficients(tables: CapacitanceInfo, coefficients: CandidateCapacitanceCoefficients, row_index: int):
    if coefficients.HasField('overlap'):
        tables.overlaps[row_index].capacitance = coefficients.overlap.area_capacitance_af_per_um2
    elif coefficients.HasField('substrate'):
        row = tables.substrates[row_index]
        row.area_capacitance = coefficients.substrate.area_capacitance_af_per_um2
        row.perimeter_capacitance = coefficients.substrate.perimeter_capacitance_af_per_um
    elif coefficients.HasField('sidewall'):
        row = tables.sidewalls[row_index]
        row.capacitance = coefficients.sidewall.coefficient_af
        row.offset = coefficients.sidewall.separation_offset_um
    elif coefficients.HasField('sideoverlap'):
        tables.sideoverlaps[row_index].capacitance = coefficients.sideoverlap.capacitance_af_per_um
    else:
        raise NotImplementedError(f'Candidate coefficient kind for {coefficients}')


def _stage_capacitance_dataset(catalog: TechnologyCatalog, directory: Path, source_id: str,
                               decisions: List[_FitDecision]):
    source, = (item for item in catalog.datasets if item.kind == TechnologyDatasetFile.CAPACITANCE
               and item.id == source_id)
    dataset = read_message(artifact_path(directory, source.file.path), TechnologyDataset())
    dataset.id = _CANDIDATE_ID
    dataset.description = 'Review candidate derived from the nominal capacitance dataset and replayed fits'
    for decision in decisions:
        fit = decision.fit
        for row, index in zip(fit.rows, decision.row_indices, strict=True):
            _apply_coefficients(dataset.capacitance.capacitance, row.candidate_coefficients, index)
        targets = ', '.join(row.target.id for row in fit.rows)
        fit_source_id = f'calibration-fit-{fit.fit_sha256}'
        dataset.provenance.sources.add(id=fit_source_id, description='Replayed calibration fit report',
                                       uri=f'urn:sha256:{fit.fit_sha256}', sha256=fit.fit_sha256)
        dataset.provenance.assumptions.add(
            id=fit_source_id, description=f'Review coefficients for {targets}',
            reason='Unchanged rows retain the authored base data revision. Fitted values are for review.',
            source_ids=[fit_source_id],
        )

    relative = f'capacitance/{_CANDIDATE_ID}.pb.json'
    result = directory / relative
    result.parent.mkdir(exist_ok=True)
    write_message(result, dataset)
    reference = catalog.datasets.add(id=dataset.id, kind=TechnologyDatasetFile.CAPACITANCE).file
    reference.path = relative
    reference.sha256 = sha256_file(result)
