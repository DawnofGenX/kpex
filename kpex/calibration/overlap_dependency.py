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

"""Bind a replayed overlap fit to the fixed input of a qualified fringe study."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .coefficient_bindings import to_attofarads
from .validation import CalibrationError
from kpex_protobuf.kpex.calibration.coefficients_pb2 import CalibrationFixedInput
from kpex_protobuf.kpex.calibration.fringe_fit_pb2 import CalibrationFringeOverlapDependency
from kpex_protobuf.kpex.calibration.overlap_fit_pb2 import CalibrationOverlapFitReport
from kpex_protobuf.kpex.calibration.preparation_pb2 import CalibratedTechnology

if TYPE_CHECKING:
    from .fit_replay import VerifiedFit


class OverlapDependencyError(CalibrationError):
    """The supplied overlap fit cannot serve as fixed input to the fringe fit."""


@dataclass(frozen=True)
class VerifiedOverlapInput:
    verified: 'VerifiedFit'
    report: CalibrationOverlapFitReport
    area_capacitance_af_per_um2: float

    def to_proto(self) -> CalibrationFringeOverlapDependency:
        return CalibrationFringeOverlapDependency(fit_sha256=self.verified.fit_sha256,
                                                   study_sha256=self.report.study_sha256,
                                                   qualification_sha256=self.report.qualification_sha256)

    def require_compatible(self, fixed_input: CalibrationFixedInput, technology: CalibratedTechnology):
        # The target and fixed input can have different identifiers. Their
        # shared reference includes both ordered canonical layers and profiles.
        if not fixed_input.HasField('overlap') or self.report.target.overlap != fixed_input.overlap:
            raise OverlapDependencyError(f"Overlap fit target '{self.report.target.id}' differs from fixed "
                                         f"overlap '{fixed_input.id}' in its ordered layer/profile binding")
        if (not technology.HasField('selection') or technology.selection.scenario_id != 'nominal'
                or technology.physical_stack_sha256 != self.report.physical_stack_sha256):
            raise OverlapDependencyError('Overlap fit and fringe study require the same nominal technology and physical stack')
        for case in self.report.case_technologies.values():
            recorded = CalibratedTechnology()
            recorded.CopyFrom(case)
            if recorded.HasField('selection'):
                # Moving the catalog keeps the selected byte identities.
                recorded.selection.catalog_path = technology.selection.catalog_path
            if recorded != technology:
                raise OverlapDependencyError('Overlap fit and fringe study require the same nominal technology and physical stack')


def checked_overlap_input(verified: 'VerifiedFit') -> VerifiedOverlapInput:
    """Use only the accepted overlap area term from replayed evidence."""
    fit = verified.report
    if not isinstance(fit, CalibrationOverlapFitReport) or not fit.target.HasField('overlap'):
        raise OverlapDependencyError('Fringe fitting requires an overlap fit input')
    if fit.fit.status != fit.fit.ACCEPTED or not fit.fit.HasField('area_coupling_f_per_um2'):
        raise OverlapDependencyError('Fringe fitting requires an accepted overlap fit input')
    if not fit.case_technologies:
        raise OverlapDependencyError('Overlap fit has no case technology selections')
    area_af = to_attofarads(fit.fit.area_coupling_f_per_um2)
    if area_af <= 0:
        raise OverlapDependencyError('Fringe fitting requires a positive overlap area coefficient')
    return VerifiedOverlapInput(verified, fit, area_af)
