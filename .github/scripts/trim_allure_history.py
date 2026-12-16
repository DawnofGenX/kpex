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

"""Keep Allure's per-test history within its trend window and GitHub's file limit."""

import json
from pathlib import Path
import sys


# Leave room below GitHub's 100 MiB limit even for unusually large failure details.
MAX_HISTORY_BYTES = 48 * 1024 * 1024


def trim_history(directory: Path, max_bytes: int = MAX_HISTORY_BYTES):
    path = directory / "history.json"
    history = json.loads(path.read_bytes())
    trend = json.loads((directory / "history-trend.json").read_bytes())

    # Allure orders the trend newest first. A rerun can reuse a report URL.
    reports = list(dict.fromkeys(row["reportUrl"].rstrip("/") for row in trend if row.get("reportUrl")))
    report_count = len(reports)
    before = path.stat().st_size
    while True:
        keep = set(reports)
        for test_id, test in list(history.items()):
            # A test may be absent from a partial run. Keep its earlier results
            # while the report they link to is still in the trend.
            test["items"] = [item for item in test["items"]
                             if item.get("reportUrl", "").partition("#")[0].rstrip("/") in keep]
            if not test["items"]:
                del history[test_id]

        data = json.dumps(history, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(data) <= max_bytes:
            break
        if not reports:
            raise ValueError("The history budget must fit an empty JSON object")
        reports.pop()

    if len(reports) < report_count:
        print(f"::warning::Allure per-test history exceeded {max_bytes} bytes, kept {len(keep)} reports")
    path.write_bytes(data)
    print(f"Allure per-test history: {before} -> {len(data)} bytes, {len(history)} tests")


if __name__ == "__main__":
    trim_history(Path(sys.argv[1]))
