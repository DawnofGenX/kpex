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

"""
Build FasterCap geometry from a resolved PEX25D scene.

The solids come from :func:`kpex.plugin_api.v1.scene_solids`, and the occupancy
rule maps onto the model generator almost for free.
:meth:`FasterCapModelBuilder.generate` legalizes overlapping regions by the
order materials were added, conductors ahead of every dielectric — which is
exactly the PEX25D rule once the dielectrics are added in ascending wrap depth,
the order of the solids. The innermost film wins and nothing has to be
subtracted by hand.
"""

from __future__ import annotations

from fractions import Fraction
from typing import *

from ..log import debug, info, warning
from ..plugin_api.v1 import (ExportError, GroundGeometryError, SceneSolid, SolidKind,
                             require_scene_capabilities, scene_solids)
from .fastercap_model_generator import FasterCapModelBuilder, FasterCapModelGenerator
from .pcb_reference import FasterCapPCBReference, material_names
from ..klayout.native_coordinates import is_supported_native_coordinate

if TYPE_CHECKING:
    from .pex25d_exporter import FasterCapModelOptions

    from kpex_protobuf.kpex.pex25d.pex25d_scene_pb2 import PEX25DScene


class PEX25DFasterCapModelBuilder:
    """Convert one scene and its export settings into solver geometry."""

    def __init__(self, scene: PEX25DScene, options: FasterCapModelOptions):
        from .pex25d_exporter import FasterCapSceneExporter

        # This builder also serves callers that never go through exporter dispatch.
        require_scene_capabilities(FasterCapSceneExporter, scene, FasterCapSceneExporter.name)
        self.scene = scene
        self.options = options
        from ..pex25d.accounting import SceneCapacitanceMap
        self.accounting = SceneCapacitanceMap(scene)
        self.pcb = FasterCapPCBReference.from_scene(scene)
        self.material_names = material_names(scene)
        self.body_names = self.pcb.body_names if self.pcb else self.accounting.body_names

    def build(self) -> FasterCapModelGenerator:
        from ..pex25d.exporters import validate_export_scene
        validate_export_scene(self.scene)
        if self.scene.capacitance_accounting.regions:
            from ..klayout.pex25d_accounting import validate_accounting_geometry
            try:
                validate_accounting_geometry(self.scene)
            except (ValueError, GroundGeometryError) as exc:
                raise ExportError(f'Invalid capacitance accounting geometry: {exc}') from exc
        background = self.scene.background
        if not self.scene.HasField('background'):
            raise ExportError("The scene declares no background dielectric")
        if not self.scene.HasField('ground_plane') and not self.pcb:
            warning("The scene declares no ground plane")

        solids = scene_solids(self.scene, field_margin_um=self.options.field_margin_um)
        # Coordinates stay in grid units and the model's DBU *is* the grid (in µm),
        # so nothing is rescaled and no precision is lost on the way out.
        builder = FasterCapModelBuilder(dbu=float(solids.grid_um),
                                        k_void=background.permittivity,
                                        delaunay_amax=self.options.delaunay_amax,
                                        delaunay_b=self.options.delaunay_b)

        # Ascending wrap depth, which the resolver already established, so that
        # the generator's own precedence matches the occupancy rule.
        for dielectric in self.scene.dielectrics:
            name = self.material_names[dielectric.name]
            if name is not None:
                builder.add_material(name=name, k=dielectric.permittivity)
        for solid in solids.solids:
            self.add_solid(builder, solid, solids.grid_um)

        if self.pcb and self.pcb.enclosure_conductor:
            self.pcb.add_enclosure(self.scene, builder, solids.grid_um)
        generator = builder.generate()
        if generator is None:
            raise ExportError("The scene produced no geometry")
        if self.pcb and not generator.conductor_names():
            raise ExportError("A finite-reference deck requires conductor panels")
        return generator

    def add_solid(self, builder: FasterCapModelBuilder, solid: SceneSolid, grid_um: Fraction):
        def um(grid_units: int) -> float:
            return float(grid_units * grid_um)

        for prism in solid.prisms:
            # Check integer coordinates before conversion can round two faces
            # to the same elevation. Vertical panels also need a native span.
            height_units = prism.zhigh - prism.zlow
            if not all(is_supported_native_coordinate(v) for v in (prism.zlow, prism.zhigh, height_units)):
                raise ExportError(f"FasterCap solid '{solid.name}' exceeds the meshing grid: "
                                  f"Z from {prism.zlow} to {prism.zhigh}")
            z, height = um(prism.zlow), um(height_units)
            match solid.kind:
                case SolidKind.GROUND_PLANE:
                    info(f"Ground plane {solid.name}: z={z}, height={height}")
                    builder.add_conductor(net_name=self.accounting.reference_name,
                                          layer=prism.region, z=z, height=height,
                                          group_name=self.body_names[solid.body])
                case SolidKind.CONDUCTOR:
                    # A FLOATING conductor belongs to no net and is solved under its own
                    # shortname; everything else is reported per net.
                    name = (self.body_names[solid.body] if self.pcb else
                            self.accounting.conductor_name(solid.conductor, solid.conductor_region))
                    debug(f"Conductor {name}, layer {solid.conductor_region.layer}: "
                          f"z={z}, height={height}")
                    builder.add_conductor(net_name=name, layer=prism.region, z=z, height=height,
                                          group_name=self.body_names[solid.body])
                case SolidKind.DIELECTRIC:
                    info(f"Dielectric {solid.name}: z={z}, height={height}")
                    material = self.material_names[solid.name]
                    if material is not None:
                        builder.add_dielectric(material_name=material, layer=prism.region, z=z, height=height)
                case _:
                    raise NotImplementedError(f"FasterCap export of {solid.kind!r} solids "
                                              f"is not implemented")
