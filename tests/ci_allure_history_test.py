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

"""Regression tests for the Allure history shared by numbered reports and the next run."""

import json
from pathlib import Path
import runpy
from typing import Dict, List

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / ".github/scripts/trim_allure_history.py"
trim_history = runpy.run_path(str(SCRIPT))["trim_history"]
NEW = "https://example.org/allure/10"
OLD = "https://example.org/allure/9"


def write_history(directory: Path, reports: List[str], history: Dict) -> Path:
    trend = [{"reportUrl": url} for url in reports]
    (directory / "history-trend.json").write_text(json.dumps(trend), encoding="utf-8")
    path = directory / "history.json"
    path.write_text(json.dumps(history), encoding="utf-8")
    return path


def test_keep_only_linked_items_including_tests_missing_from_latest_run(tmp_path: Path):
    # One-off test IDs accumulated forever, including after their reports expired.
    expired = {"reportUrl": NEW + "0/#testresult/expired"}
    previous = {"reportUrl": OLD + "/#testresult/previous"}
    current = {"reportUrl": NEW + "/#testresult/current"}
    stats = {"total": 3, "passed": 3}
    path = write_history(tmp_path, [NEW, OLD], {
        "obsolete": {"items": [expired]},
        "partial": {"items": [previous]},
        "active": {"statistic": stats, "items": [current, previous, expired]},
    })
    trend = tmp_path / "history-trend.json"
    before = trend.read_bytes()

    trim_history(tmp_path)
    assert json.loads(path.read_bytes()) == {
        "partial": {"items": [previous]},
        "active": {"statistic": stats, "items": [current, previous]},
    }
    assert trend.read_bytes() == before


@pytest.mark.parametrize("headroom", [-1, 0, 1])
def test_drop_oldest_report_only_when_utf8_bytes_exceed_budget(tmp_path: Path, headroom: int):
    # An unusually large failure message can exhaust the budget even within the trend.
    current = {"reportUrl": NEW + "/#testresult/new", "statusDetails": "µm"}
    previous = {"reportUrl": OLD + "/#testresult/old"}
    both = {"active": {"items": [current, previous]}, "older": {"items": [previous]}}
    path = write_history(tmp_path, [NEW, NEW, OLD], both)
    limit = len(json.dumps(both, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + headroom

    trim_history(tmp_path, max_bytes=limit)
    assert path.stat().st_size <= limit
    assert json.loads(path.read_bytes()) == (both if headroom >= 0 else {"active": {"items": [current]}})


def test_single_oversized_run_leaves_valid_empty_history(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    path = write_history(tmp_path, [NEW], {"active": {"items": [{"reportUrl": NEW + "/#testresult/one"}]}})
    trim_history(tmp_path, max_bytes=2)
    assert json.loads(path.read_bytes()) == {}
    assert "::warning::" in capsys.readouterr().out
    trim_history(tmp_path)
    assert path.read_bytes() == b"{}"
