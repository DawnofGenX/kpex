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

"""Translate the material stack array from Ucamco's Gerber Job format (2020.08 §2.5)."""

from decimal import Decimal
import hashlib
import math
from typing import Any, Dict

from kpex.gerber.inventory import parse_job
from kpex.tech_info import TechDefError
from kpex_protobuf.kpex.tech.process_stack_pb2 import BoardStackup
from kpex_protobuf.kpex.tech.tech_catalog_pb2 import BoardJobStackup


def _number(row: Dict[str, Any], key: str) -> float:
    raw = row[key]
    if type(raw) not in (int, Decimal):
        raise TechDefError(f'Gerber Job {key} must be a JSON number')
    if isinstance(raw, Decimal) and not raw.is_finite():
        raise TechDefError(f'Invalid Gerber Job {key}: {raw}')
    try:
        value = float(raw * (1000 if key in ('Thickness', 'BoardThickness') else 1))
    except ArithmeticError as exc:
        raise TechDefError(f'Invalid Gerber Job {key}: {raw}') from exc
    if not math.isfinite(value) or value <= 0 or (key == 'DielectricConstant' and value < 1):
        raise TechDefError(f'Invalid Gerber Job {key}: {raw}')
    return value


def gerber_job_stackup(data: bytes, source_uri: str, stack: BoardStackup) -> BoardJobStackup:
    """Register a complete top-to-bottom MaterialStackup against a selected physical stack.

    FileFunction and artwork registration belong to the artwork reader. MaterialStackup
    names are free text, so numeric properties are matched by physical ply order.
    """
    try:
        job = parse_job(data)
    except ValueError as exc:
        raise TechDefError(f'Invalid Gerber Job JSON {source_uri}: {exc}') from exc
    copper_count = sum(l.HasField('copper') for l in stack.layers)
    count = job.get('GeneralSpecs', {}).get('LayerNumber', copper_count)
    if type(count) is not int or count != copper_count:
        raise TechDefError(f'Gerber Job LayerNumber {count!r} conflicts with {copper_count} copper plies')
    result = BoardJobStackup()
    result.source.id = 'gerber-job'
    result.source.uri = source_uri
    result.source.sha256 = hashlib.sha256(data).hexdigest()
    result.source.description = 'Gerber Job material stack, top-to-bottom. Base thicknesses are in mm.'
    if 'BoardThickness' in job.get('GeneralSpecs', {}):
        result.finished_thickness_um = _number(job['GeneralSpecs'], 'BoardThickness')
    if 'MaterialStackup' not in job:
        result.source.description += ' No MaterialStackup provided; layer values come from the selected preset.'
        return result
    rows = job['MaterialStackup']
    if not isinstance(rows, list) or not rows:
        raise TechDefError('Gerber Job MaterialStackup must be a nonempty array when supplied')
    layers = list(reversed(stack.layers))
    index = 0
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('Type'), str) or 'Substacks' in row:
            raise TechDefError('Expected one complete material stack with an identified Type for each ply')
        if 'Name' in row and not isinstance(row['Name'], str):
            raise TechDefError('Gerber Job ply Name must be text')
        kind = row['Type'].casefold()
        if kind in ('legend', 'solderpaste', 'soldermask'):
            if index not in (0, len(layers)):
                raise TechDefError(f'Unexpected surface {row["Type"]} inside the laminate')
            if kind == 'soldermask':
                side = 'top_mask' if index == 0 else 'bottom_mask'
                if result.HasField(side):
                    raise TechDefError(f'Ambiguous Gerber Job: multiple {side} coatings')
                mask = getattr(result, side)
                mask.SetInParent()
                if 'Thickness' in row:
                    mask.thickness_um = _number(row, 'Thickness')
                if 'DielectricConstant' in row:
                    mask.relative_permittivity = _number(row, 'DielectricConstant')
            continue
        if index >= len(layers):
            raise TechDefError(f'Unexpected additional {row["Type"]} material in Gerber Job')
        layer = layers[index]
        expected = 'copper' if layer.HasField('copper') else 'dielectric'
        # Gerber Job §2.5 gives Name no board function. Even labels that
        # coincide with a preset name cannot override the physical order.
        if kind != expected:
            raise TechDefError(f'Gerber Job ply {index + 1} conflicts with {expected} {layer.name}')
        entry = result.layers.add(name=layer.name)
        if 'Thickness' in row:
            if kind == 'copper':
                entry.base_foil_thickness_um = _number(row, 'Thickness')
            else:
                entry.thickness_um = _number(row, 'Thickness')
        if 'DielectricConstant' in row:
            if kind == 'copper':
                raise TechDefError(f'DielectricConstant is ambiguous on copper {layer.name}')
            entry.relative_permittivity = _number(row, 'DielectricConstant')
        if 'Material' in row and kind == 'dielectric':
            material = row['Material']
            if not isinstance(material, str) or not material.strip():
                raise TechDefError(f'Invalid Gerber Job material for {layer.name}')
            entry.dielectric_material = material
        index += 1
    if index != len(layers):
        raise TechDefError(f'Incomplete Gerber Job material stack; expected {len(layers)} physical plies')
    return result
