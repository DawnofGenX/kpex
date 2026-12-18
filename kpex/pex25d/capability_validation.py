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

"""Validate mandatory format capabilities before interpreting an artifact."""

from __future__ import annotations

from typing import Any, Dict, Set

from .diagnostics import Diagnostic, DiagnosticsReport, Severity, Tier
from .protobuf import pex25d_capabilities_pb2, pex25d_dielectric_pb2, pex25d_scene_pb2


def capability_names() -> Dict[str, int]:
    """Symbolic text names understood by this implementation."""
    schema = pex25d_capabilities_pb2()
    return {
        'CAPACITANCE_ACCOUNTING': schema.REQUIRED_CAPABILITY_CAPACITANCE_ACCOUNTING,
        'FINITE_REFERENCE': schema.REQUIRED_CAPABILITY_FINITE_REFERENCE,
        'DIELECTRIC_SLABS': schema.REQUIRED_CAPABILITY_DIELECTRIC_SLABS,
        'DIELECTRIC_SLAB_FOOTPRINTS': schema.REQUIRED_CAPABILITY_DIELECTRIC_SLAB_FOOTPRINTS,
    }


def validate_required_capabilities(message: Any, report: DiagnosticsReport) -> bool:
    """Reject unknown mandatory semantics, including numeric protobuf enum values."""
    before = report.num_errors
    schema = pex25d_capabilities_pb2()
    supported = capability_names()
    seen: Set[int] = set()
    for capability in message.required_capabilities:
        if capability not in supported.values():
            report.add(Diagnostic(code='PEX25D-E0280', severity=Severity.ERROR, tier=Tier.SEMANTIC,
                                  message=f"Unsupported required capability {capability}; supported: {', '.join(supported)}"))
        if capability in seen:
            report.add(Diagnostic(code='PEX25D-E0280', severity=Severity.ERROR, tier=Tier.SEMANTIC,
                                  message=f'Required capability {capability} appears more than once'))
        seen.add(capability)
    is_scene = message.DESCRIPTOR is pex25d_scene_pb2().PEX25DScene.DESCRIPTOR
    has_parts = is_scene and any(region.accounting_part_id or region.accounting_regions
                                 for conductor in message.conductors for region in conductor.regions)
    if (message.HasField('capacitance_accounting') or has_parts) and \
            schema.REQUIRED_CAPABILITY_CAPACITANCE_ACCOUNTING not in seen:
        report.add(Diagnostic(code='PEX25D-E0280', severity=Severity.ERROR, tier=Tier.SEMANTIC,
                              message='Capacitance accounting requires REQUIRES CAPABILITIES CAPACITANCE_ACCOUNTING in the header'))
    if message.HasField('electrical_reference') and schema.REQUIRED_CAPABILITY_FINITE_REFERENCE not in seen:
        report.add(Diagnostic(code='PEX25D-E0280', severity=Severity.ERROR, tier=Tier.SEMANTIC,
                              message='ELECTRICAL_REFERENCE requires REQUIRES CAPABILITIES FINITE_REFERENCE'))
    if schema.REQUIRED_CAPABILITY_FINITE_REFERENCE in seen and not message.HasField('electrical_reference'):
        report.add(Diagnostic(code='PEX25D-E0219', severity=Severity.ERROR, tier=Tier.SEMANTIC,
                              message='FINITE_REFERENCE requires an ELECTRICAL_REFERENCE record'))
    slab_kind = pex25d_dielectric_pb2().DIELECTRIC_KIND_SLAB
    if any(d.kind == slab_kind or (not is_scene and d.HasField('slab')) for d in message.dielectrics) and \
            schema.REQUIRED_CAPABILITY_DIELECTRIC_SLABS not in seen:
        report.add(Diagnostic(code='PEX25D-E0280', severity=Severity.ERROR, tier=Tier.SEMANTIC,
                              message='DIELECTRIC_SLAB requires REQUIRES CAPABILITIES DIELECTRIC_SLABS'))
    if any((d if is_scene else d.slab).HasField('footprint') for d in message.dielectrics) and \
            schema.REQUIRED_CAPABILITY_DIELECTRIC_SLAB_FOOTPRINTS not in seen:
        report.add(Diagnostic(code='PEX25D-E0280', severity=Severity.ERROR, tier=Tier.SEMANTIC,
                              message='Finite slab footprints require REQUIRES CAPABILITIES DIELECTRIC_SLAB_FOOTPRINTS'))
    return report.num_errors == before
