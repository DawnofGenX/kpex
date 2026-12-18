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

"""Fit line capacitance, retaining directional error and an independent 30 mm holdout."""

import argparse
from pathlib import Path
import sys
from typing import Final, List, Optional, Sequence, Tuple

from google.protobuf.json_format import ParseError
from scipy.constants import epsilon_0
from scipy.special import ellipk

from kpex.calibration.length_fit import LengthFit, LengthFitPolicy, LengthObservation, fit_length_series
from kpex.calibration.validation import CalibrationError
from kpex.common.artifacts import ArtifactError, sha256_file
from kpex.common.capacitance_evaluation import charge_rows, validate_matrix_metadata
from kpex.fastercap.fastercap_error import FasterCapError
from kpex.fastercap.numerical_report import read_numerical_report
from kpex.fastercap.pcb_capacitance import reciprocity_error
from kpex.fastercap.result_collection import native_fastercap_matrix
from kpex.util.protobuf_json import parse_protobuf_json
from kpex_protobuf.kpex.calibration.patterns_pb2 import TRAINING, VALIDATION
from kpex_protobuf.kpex.result.capacitance_matrix_pb2 import (
    ElectrostaticBoundaryConditions as Boundary, MaxwellCapacitanceMatrix as Matrix,
)

from .make_coupon import Coupon


LENGTHS_MM: Final[Tuple[int, ...]] = (10, 20, 30, 40)


def open_air_limit_pf_m() -> float:
    # Thin strips, infinite lateral grounds, no lower plane, no enclosing box.
    # Zhong eq. (2.95), https://knowledge.uchicago.edu/record/1723/files/Zhong_uchicago_0330D_14694.pdf#page=37
    # scipy.special.ellipk takes the parameter m = k², not the modulus k.
    k = 250 / (250 + 2 * 250)
    return 4 * epsilon_0 * 1e12 * ellipk(k * k) / ellipk(1 - k * k)


def check_signs(path: Path, matrix: Matrix):
    # Even an entry outside the fitted SIG row can expose a flawed solve.
    # Preserve the report and reject the comparison without clipping values.
    values = charge_rows(matrix)
    for i, body in enumerate(matrix.conductor_ids):
        for j, drive in enumerate(matrix.conductor_ids):
            value = values[i, j]
            if (i == j and value <= 0) or (i != j and value > 0):
                raise ValueError(f'Invalid Maxwell matrix sign in {path}: Q({body})/V({drive}) = {value:g} F')


def fastercap_matrices(coupon: Coupon, reports: Sequence[Path]) -> List[Matrix]:
    names = {'SIG', 'GND'}
    if coupon.grounded_box:
        names.add('KPEX_EXTERIOR')
    matrices = []
    for length, path in zip(LENGTHS_MM, reports, strict=True):
        report = read_numerical_report(path, expected_input=coupon.stem(length) + '.lst')
        matrix = native_fastercap_matrix(report, names)
        check_signs(path, matrix)
        matrices.append(matrix)
    return matrices


def palace_matrices(coupon: Coupon, paths: Sequence[Path]) -> List[Matrix]:
    matrices = []
    for length, path in zip(LENGTHS_MM, paths, strict=True):
        expected = coupon.stem(length) + '.pb.json'
        if path.name != expected:
            raise ValueError(f'Expected Palace matrix named {expected}')
        matrix = parse_protobuf_json(path.read_text(encoding='utf-8'), Matrix())
        validate_matrix_metadata(matrix)
        if (matrix.conductor_selection != Matrix.ALL_CONDUCTORS or set(matrix.conductor_ids) != {'SIG', 'GND'}
                or matrix.boundary_conditions.outer_boundary != Boundary.GROUND):
            raise ValueError(f'Expected all SIG and GND terminals with grounded exterior in {path}')
        check_signs(path, matrix)
        matrices.append(matrix)
    return matrices


def fit(matrices: Sequence[Matrix], policy: LengthFitPolicy, drive: str = 'SIG', body: str = 'SIG') -> LengthFit:
    observations = []
    for length, matrix in zip(LENGTHS_MM, matrices, strict=True):
        ids = list(matrix.conductor_ids)
        value = float(charge_rows(matrix)[ids.index(body), ids.index(drive)])
        role = VALIDATION if length == 30 else TRAINING
        observations.append(LengthObservation(f'{length}mm', role, 1000 * length,
                                               value if drive == body else -value))
    return fit_length_series(observations, policy)


def print_fit(label: str, result: LengthFit):
    held, = result.validation_samples
    slope = result.distributed_coupling_f_per_um
    error_pct = f'{100 * held.residual_f / (slope * held.length_um):.3f}' if slope else 'n/a'
    print(f'{label},{slope * 1e18:.4f},{result.end_correction_f * 1e15:.4f},'
          f'{held.solver_coupling_f * 1e15:.4f},{held.predicted_coupling_f * 1e15:.4f},'
          f'{held.residual_f * 1e15:+.4f},{error_pct},{"|".join(result.diagnostics) or "pass"}')


def print_diagnostics(matrices: Sequence[Matrix], grounded: bool):
    print('\nlength_mm,signal_ground_reciprocity_pct' + (',closed_box_charge_sum_pct_of_signal_charge'
                                                      if grounded else ''))
    for length, matrix in zip(LENGTHS_MM, matrices, strict=True):
        ids = list(matrix.conductor_ids)
        signal, ground = ids.index('SIG'), ids.index('GND')
        charges = charge_rows(matrix)
        error = reciprocity_error(charges[ground, signal], charges[signal, ground])
        discrepancy = f'{error * 100:.3f}' if error is not None else 'n/a'
        fields = [str(length), discrepancy]
        if grounded:
            load = charges[signal, signal]
            fields.append(f'{100 * sum(charges[:, signal]) / load:+.3f}' if load else 'n/a')
        print(','.join(fields))


def summarize(args: argparse.Namespace, coupon: Coupon):
    policy = LengthFitPolicy(args.residual_budget_ff * 1e-15)
    if args.palace and not coupon.grounded_box:
        raise ValueError('Palace comparison requires --grounded-box for the same exterior boundary')
    fine = fastercap_matrices(coupon, args.reports)
    results = [('C[SIG;SIG]', fit(fine, policy)),
               ('-C[SIG;GND]', fit(fine, policy, 'SIG', 'GND')),
               ('-C[GND;SIG]', fit(fine, policy, 'GND', 'SIG'))]
    if coupon.grounded_box:
        results.append(('-C[SIG;KPEX_EXTERIOR]', fit(fine, policy, 'SIG', 'KPEX_EXTERIOR')))
    if args.coarse:
        for length, fine_path, coarse_path in zip(LENGTHS_MM, args.reports, args.coarse, strict=True):
            # Compare the current bytes on every call. A new copy can keep
            # both the size and timestamp of the previous report.
            if sha256_file(fine_path) == sha256_file(coarse_path):
                raise ValueError(f'Use distinct coarse and fine reports at {length} mm for the refinement check')
        coarse = fit(fastercap_matrices(coupon, args.coarse), policy)
        results.append(('Coarse C[SIG;SIG]', coarse))
    if args.palace:
        palace = fit(palace_matrices(coupon, args.palace), policy)
        results.append(('Palace C[SIG;SIG]', palace))

    print('quantity,slope_pF_per_m,end_fF,observed_30mm_fF,predicted_30mm_fF,error_fF,'
          'error_pct_of_line_term,fit_diagnostics')
    for label, result in results:
        print_fit(label, result)
    print_diagnostics(fine, coupon.grounded_box)
    load = results[0][1]
    slope = load.distributed_coupling_f_per_um * 1e18
    print('\nHoldout target = 1% of the distributed contribution')
    if not slope:
        print('Zero signal slope. Relative slope and holdout checks are undefined.')
        return
    if args.coarse:
        change = abs(slope - coarse.distributed_coupling_f_per_um * 1e18) / slope
        print(f'Refinement change = {change:.2%} (target 1%)')
    if args.palace:
        other = palace.distributed_coupling_f_per_um * 1e18
        difference = 2 * abs(slope - other) / (slope + other)
        print(f'Engine difference = {difference:.2%} of mean slope (target 3%)')
    if not coupon.layers and not coupon.grounded_box:
        limit = open_air_limit_pf_m()
        print(f'Open thin-strip limit = {limit:.4f} pF/m, difference = {slope / limit - 1:+.2%} (target 2%)')


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    Coupon.add_options(parser)
    parser.add_argument('reports', type=Path, nargs=4, metavar='REPORT',
                        help='FasterCap reports for lengths 10, 20, 30 and 40 mm, in that order')
    parser.add_argument('--coarse', type=Path, nargs=4, metavar='REPORT', help='coarser mesh in the same order')
    parser.add_argument('--palace', type=Path, nargs=4, metavar='MATRIX',
                        help='Palace MaxwellCapacitanceMatrix protobuf JSON for each grounded-box run')
    parser.add_argument('--residual-budget-ff', type=float, required=True,
                        help='absolute residual budget for the KPEX length fitter, in femtofarads')
    args = parser.parse_args(argv)
    coupon = Coupon.from_options(parser, args)
    try:
        summarize(args, coupon)
    except (ArtifactError, CalibrationError, FasterCapError, OSError, ParseError, ValueError, RecursionError) as exc:
        print(f'{parser.prog}: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
