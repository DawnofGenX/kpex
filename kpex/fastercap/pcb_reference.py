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

"""Native FasterCap labels and the conducting enclosure of a finite-reference scene."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re
from typing import Any, Dict, List, Optional

from ..pex25d.electrical import BodyKind, ElectricalBody, solver_body_names
from ..plugin_api.v1 import ExportError


def material_names(scene: Any) -> Dict[str, Optional[str]]:
    """Slab interfaces and native filenames are independent of the electrical reference."""
    from ..pex25d.protobuf import pex25d_dielectric_pb2
    kinds = pex25d_dielectric_pb2()
    # A uniform slab intersects no other dielectric except at its faces.
    # Adjacent slabs with equal epsilon are one electrostatic material.
    by_epsilon: Dict[float, Optional[str]] = {scene.background.permittivity: None}
    materials: Dict[str, Optional[str]] = {}
    for dielectric in scene.dielectrics:
        if dielectric.kind != kinds.DIELECTRIC_KIND_SLAB:
            if not scene.HasField('electrical_reference'):
                materials[dielectric.name] = dielectric.name
                continue
            raise ExportError('FasterCap finite-reference scenes support dielectric slabs and background')
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', dielectric.name):
            raise ExportError(f"Slab '{dielectric.name}' requires a filename-safe FasterCap material name")
        materials[dielectric.name] = by_epsilon.setdefault(dielectric.permittivity, dielectric.name)
    return materials


@dataclass(frozen=True)
class FasterCapPCBReference:
    body_names: Dict[ElectricalBody, str]
    reference_conductor: Optional[str]
    enclosure_conductor: Optional[str]

    @classmethod
    def from_scene(cls, scene: Any) -> Optional[FasterCapPCBReference]:
        if not scene.HasField('electrical_reference'):
            return None
        if scene.HasField('capacitance_accounting'):
            raise ExportError('FasterCap PCB reference export requires an all-conductor Maxwell matrix')
        ref = scene.electrical_reference
        names = solver_body_names(scene)
        used = set(names.values())
        for index, body in enumerate(sorted(names, key=lambda b: (b.kind.value, b.name)), start=1):
            # Native N lines and filenames are whitespace-delimited. Keep the
            # original net name in the body map when it needs a solver alias.
            if not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', names[body]):
                label = f'KPEX_BODY_{index}'
                while label in used:
                    label += '_'
                names[body] = label
                used.add(label)
        enclosure = None
        if ref.exterior == ref.GROUNDED:
            enclosure = 'KPEX_EXTERIOR'
            while enclosure in used:
                enclosure += '_'
        reference = names.get(ElectricalBody(BodyKind.NET, ref.net)) if ref.net else None
        return cls(names, reference, enclosure)

    @staticmethod
    def wall_thickness(box: Any) -> int:
        # The electrostatic boundary is the *inner* surface. The thickness
        # outside it has no effect on a grounded cavity's interior. Avoid
        # introducing extremely thin triangles on the artificial outer shell.
        shortest = min(getattr(box.upper_right, a) - getattr(box.lower_left, a) for a in 'xyz')
        return max(1, shortest // 4)

    def comments(self, scene: Any) -> List[str]:
        ref = scene.electrical_reference
        lines = [f'Finite reference conductor: {self.reference_conductor or "(exterior only)"}',
                 f'Exterior: {ref.Exterior.Name(ref.exterior)}']
        if self.enclosure_conductor:
            ll, ur = ref.box.lower_left, ref.box.upper_right
            lines += [f'Grounded enclosure conductor: {self.enclosure_conductor}',
                      f'Inner LL {ll.x} {ll.y} {ll.z} UR {ur.x} {ur.y} {ur.z} (scene grid units)',
                      f'Outward shell thickness: {self.wall_thickness(ref.box)} scene grid units']
        return lines

    def add_enclosure(self, scene: Any, builder: Any, grid_um: Fraction):
        """Extrude two lids and a ring. The generator meshes shared material faces."""
        import klayout.db as kdb
        from ..plugin_api.v1 import GroundGeometryError, check_native_ground_coordinate

        box = scene.electrical_reference.box
        ll, ur = box.lower_left, box.upper_right
        t = self.wall_thickness(box)
        try:
            for axis in 'xyz':
                lo, hi = getattr(ll, axis) - t, getattr(ur, axis) + t
                for value in (lo, hi, hi - lo):
                    check_native_ground_coordinate(value)
        except GroundGeometryError as exc:
            raise ExportError(f'FasterCap enclosure exceeds the meshing grid: {exc}') from exc
        inner = kdb.Region(kdb.Box(ll.x, ll.y, ur.x, ur.y))
        outer = kdb.Region(kdb.Box(ll.x - t, ll.y - t, ur.x + t, ur.y + t))
        for footprint, bottom, top in ((outer, ll.z - t, ll.z), (outer - inner, ll.z, ur.z),
                                      (outer, ur.z, ur.z + t)):
            builder.add_conductor(net_name=self.enclosure_conductor, layer=footprint,
                                  z=float(bottom * grid_um), height=float((top - bottom) * grid_um))
