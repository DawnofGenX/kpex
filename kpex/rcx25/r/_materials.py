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

"""Resolve the sheet and cut resistances of the selected LVS layers in layout order."""

from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple, Union

from kpex.tech_info import TechInfo
from kpex.types import CanonicalLayerName, GDSPair, LayerName, LVSLayerName
from kpex.util.number_range import NON_NEGATIVE_NUMBER, POSITIVE_MICROMETERS, POSITIVE_NUMBER
import kpex_protobuf.kpex.tech.tech_pb2 as tech_pb2


class RExtractionTechError(Exception):
    """The resistance extractor cannot model the requested layers or settings."""


@dataclass(frozen=True)
class _Layer:
    gds_pair: GDSPair
    canonical_layer_name: CanonicalLayerName
    lvs_layer_name: LVSLayerName


@dataclass(frozen=True)
class Conductor(_Layer):
    sheet_resistance_ohms: float  # Ω per square, zero for an ideal endpoint
    is_wire: bool  # wells, implants and substrate are not wires


@dataclass(frozen=True)
class Via(_Layer):
    bottom: GDSPair
    top: GDSPair
    resistance_ohm_um2: float  # resistance of a contact or via cut times its area


@dataclass
class ResistanceMaterials:
    layers: List[Union[Conductor, Via]]
    unmodeled_layers: List[str]
    wells_without_resistance: Set[str]


def _endpoint(tech: TechInfo, description: str, side: str, name: LayerName) -> GDSPair:
    pair = tech.gds_pair(name)
    if pair is None:
        raise RExtractionTechError(f"{description}: no GDS layer for the conductor {side} it, {name!r}")
    return pair


def _resistance(description: str, milliohms: float, convert: Callable[[], float],
                width: Optional[float] = None) -> float:
    if width is not None and width not in POSITIVE_MICROMETERS:
        raise RExtractionTechError(f"{description}: cut width {POSITIVE_MICROMETERS.error_message(str(width))}")
    if milliohms not in NON_NEGATIVE_NUMBER:
        raise RExtractionTechError(f"{description}: resistance {NON_NEGATIVE_NUMBER.error_message(str(milliohms))}")
    # Only an explicitly ideal material can give a zero. Keep the existing conversion order for real sheets and cuts.
    if milliohms == 0:
        return 0.0
    problem = f"{description}: positive resistance is not representable in {'Ω per square' if width is None else 'Ω·µm²'}"
    try:
        value = convert()
    except OverflowError as exc:
        raise RExtractionTechError(problem) from exc
    if value not in POSITIVE_NUMBER:
        raise RExtractionTechError(problem)
    return value


def resistance_materials(tech: TechInfo,
                         sources: Iterable[Tuple[GDSPair, LVSLayerName]]) -> ResistanceMaterials:
    """Keep the original order, including multiple LVS layers sharing the same GDS pair."""
    layers: List[Union[Conductor, Via]] = []
    LP = tech_pb2.LayerInfo.Purpose
    LK = tech_pb2.ComputedLayerInfo.Kind

    # NOTE: a layer that can't be modeled is not part of the resistance network,
    #       e.g. a via that joins nothing, which splits the networks of its nets.
    #       This is never intended, so it's an error rather than a warning (#217).
    #       It includes the LVS layers the tech info has no layer for (e.g. a via with another name)
    unmodeled_layers: List[str] = []

    # NOTE: the resistance extraction works on the layer of a GDS pair, with the shapes of all its LVS layers,
    #       so one model covers them all, including a via within a capacitor on the GDS pair of a regular via
    unmodeled_layers_by_gds_pair: Dict[GDSPair, List[str]] = defaultdict(list)

    substrate_gds_pairs = {tech.gds_pair_for_computed_layer_name[name]
                           for name in tech.tech.substrate.lvs_layer_names
                           if name in tech.gds_pair_for_computed_layer_name}
    wells_without_resistance: Set[str] = set()

    for gds_pair, lvs_layer_name in sources:
        computed_layer_info = tech.computed_layer_info_by_name.get(lvs_layer_name, None)
        if computed_layer_info is None:
            unmodeled_layers_by_gds_pair[gds_pair].append(f"LVS {lvs_layer_name} {gds_pair}: "
                                                          f"no computed layer info")
            continue

        # Device modeling already selected the layers. Ignore pin and label annotations.
        if computed_layer_info.kind in (LK.KIND_PIN, LK.KIND_LABEL):
            continue

        canonical_layer_name = tech.canonical_layer_name_by_gds_pair[gds_pair]
        layer_description = f"{canonical_layer_name} (LVS {lvs_layer_name})"
        match computed_layer_info.layer_info.purpose:
            case LP.PURPOSE_NWELL | LP.PURPOSE_PWELL:
                # A well conducts between tap contacts and device terminals. The ideal bulk substrate
                # can share a GDS pair with a well. It is not a sheet, so its terminals stay on their net.
                if gds_pair in substrate_gds_pairs:
                    continue

                layer_resistance = tech.layer_resistance_by_layer_name.get(canonical_layer_name, None)
                if layer_resistance is None:
                    wells_without_resistance.add(layer_description)
                    continue

                milliohms = layer_resistance.resistance
                resistance = _resistance(layer_description, milliohms, lambda: tech.milliohm_to_ohm(milliohms))
                layers.append(Conductor(gds_pair, canonical_layer_name, lvs_layer_name, sheet_resistance_ohms=resistance,
                                        is_wire=False))

            case LP.PURPOSE_DNWELL:
                # No via joins the deep well to the well over it. Its terminals stay on their net (#292).
                continue

            case LP.PURPOSE_NTAP | LP.PURPOSE_PTAP:
                # The contact lands on the well below the tap, neglecting the tap's own resistance.
                continue

            case LP.PURPOSE_N_IMPLANT | LP.PURPOSE_P_IMPLANT:
                # Implants only locate device terminals and have no resistive wires.
                layers.append(Conductor(gds_pair, canonical_layer_name, lvs_layer_name,
                                        sheet_resistance_ohms=0.0, is_wire=False))

            case LP.PURPOSE_METAL | LP.PURPOSE_MIM_CAP:
                # NOTE: the top plate of a MIM cap is a thin metal, which the white-box extraction keeps
                #       (the MIM cap layers are no part of the extraction in the black-box mode)
                layer_resistance = tech.layer_resistance_by_layer_name.get(canonical_layer_name, None)
                if layer_resistance is None:
                    unmodeled_layers_by_gds_pair[gds_pair].append(f"{layer_description}: no sheet resistance")
                    continue

                milliohms = layer_resistance.resistance
                resistance = _resistance(layer_description, milliohms, lambda: tech.milliohm_to_ohm(milliohms))
                layers.append(Conductor(gds_pair, canonical_layer_name, lvs_layer_name, sheet_resistance_ohms=resistance,
                                        is_wire=canonical_layer_name != tech.internal_substrate_layer_name))

            case LP.PURPOSE_CONTACT:
                contact = tech.contact_by_contact_lvs_layer_name.get(lvs_layer_name, None)
                if contact is None:
                    unmodeled_layers_by_gds_pair[gds_pair].append(f"{layer_description}: no contact")
                    continue

                bottom = _endpoint(tech, layer_description, 'below', contact.layer_below)
                top = _endpoint(tech, layer_description, 'above', contact.metal_above)
                contact_resistance = tech.contact_resistance_by_device_layer_name.get(contact.layer_below)
                if contact_resistance is None:
                    unmodeled_layers_by_gds_pair[gds_pair].append(
                        f"{layer_description}: no contact resistance for {contact.layer_below}")
                    continue

                resistance = _resistance(
                    layer_description, contact_resistance.resistance,
                    lambda: tech.milliohm_per_cut_to_ohm_um2_for_contact(contact, contact_resistance), contact.width)
                layers.append(Via(gds_pair, canonical_layer_name, lvs_layer_name, bottom, top, resistance))

            case LP.PURPOSE_VIA:
                via_resistance = tech.via_resistance_by_layer_name.get(canonical_layer_name, None)
                if via_resistance is None:
                    unmodeled_layers_by_gds_pair[gds_pair].append(f"{layer_description}: no via resistance")
                    continue
                # NOTE: the via of the process stack on the GDS pair, if it has none named after the LVS layer
                #       (e.g. the vias of a device, which the LVS deck has apart from the others)
                via_name = tech.process_layer_name_by_lvs_layer_name.get(lvs_layer_name, lvs_layer_name)
                bot_top = tech.bottom_and_top_layer_name_by_via_computed_layer_name.get(via_name, None)
                if bot_top is None:
                    unmodeled_layers_by_gds_pair[gds_pair].append(f"{layer_description}: no bottom/top layers")
                    continue
                bottom = _endpoint(tech, layer_description, 'below', bot_top[0])
                top = _endpoint(tech, layer_description, 'above', bot_top[1])
                contact = tech.contact_by_contact_lvs_layer_name[via_name]
                resistance = _resistance(
                    layer_description, via_resistance.resistance,
                    lambda: tech.milliohm_per_cut_to_ohm_um2_for_via(contact, via_resistance), contact.width)
                layers.append(Via(gds_pair, canonical_layer_name, lvs_layer_name, bottom, top, resistance))

            case _:
                unmodeled_layers_by_gds_pair[gds_pair].append(
                    f"{layer_description}: unhandled layer purpose {LP.Name(computed_layer_info.layer_info.purpose)}")

    modeled_gds_pairs = {layer.gds_pair for layer in layers}
    for gds_pair, descriptions in unmodeled_layers_by_gds_pair.items():
        if gds_pair not in modeled_gds_pairs:
            unmodeled_layers.extend(descriptions)

    return ResistanceMaterials(layers, unmodeled_layers, wells_without_resistance)
