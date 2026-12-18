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

"""Configure authenticated Ubuntu mirrors and disable the runner's unused package feed."""

from pathlib import Path
import re
from typing import Callable, Dict, List, Tuple
from urllib.parse import urlsplit

MIRROR_URI = "mirror+file:/etc/apt/apt-mirrors.txt"
# These registered mirrors use independent domains; the Ubuntu archive key still
# verifies their data. Equal priority tries them before the runner defaults (1-3).
# https://launchpad.net/ubuntu/+archivemirrors
INDEPENDENT_MIRRORS = (
    "https://mirror.math.princeton.edu/pub/ubuntu/",
    "https://mirrors.mit.edu/ubuntu/",
)
APT_CONFIG_NAME = "zzz-kpex-network"
# No retries: after a retry of a download from a mirror that can't be reached, the mirror
# transport doesn't move on to the next mirror, and apt-get waits until it is killed (#808).
# The other mirrors take the place of the retries, but sources without mirrors (PPAs) lose them.
APT_CONFIG = """Acquire::Retries "0";
Acquire::http::Timeout "20";
Acquire::https::Timeout "20";
APT::Update::Error-Mode "any";
"""


def is_ubuntu_archive(uri: str) -> bool:
    """Recognize the main Ubuntu archive, including regional cloud mirrors.

    Do not redirect ports, PPAs, snapshots or arbitrary repositories to mirrors
    of the main archive. Match complete hosts and paths, not URL substrings.
    """
    parsed = urlsplit(uri)
    return (parsed.scheme in ("http", "https")
            and re.fullmatch(r"(?:[a-z0-9-]+\.)*archive\.ubuntu\.com|security\.ubuntu\.com",
                             parsed.netloc) is not None
            and parsed.path in ("/ubuntu", "/ubuntu/")
            and not parsed.query and not parsed.fragment)


def is_unused_runner_feed(uri: str) -> bool:
    # KPEX installs nothing from this Ubuntu feed, but its 403 stops apt-get update (#820).
    parsed = urlsplit(uri)
    return (parsed.scheme in ("http", "https") and parsed.netloc.lower() == "packages.microsoft.com"
            and re.fullmatch(r"/ubuntu/[0-9]{2}\.[0-9]{2}/prod/?", parsed.path) is not None
            and not parsed.query and not parsed.fragment)


def deb822_field_lines(lines: List[str], name: str) -> List[int]:
    """Include folded values, skipping intervening comment lines as APT does."""
    indices = []
    in_field = False
    for index, line in enumerate(lines):
        if line.startswith("#"):
            continue
        if not line[0].isspace():
            field, colon, _ = line.partition(":")
            in_field = bool(colon) and field.rstrip().lower() == name.lower()
            if in_field:
                indices.clear()  # APT uses the last occurrence of a field.
        if in_field:
            indices.append(index)
    return indices


def deb822_disabled(value: str) -> bool:
    # APT skips a leading newline only when a space follows it. A tab alone
    # keeps the newline in the value passed to StringToBool.
    # https://github.com/Debian/apt/blob/2.8.2/apt-pkg/tagfile.cc#L564-L568
    value = value.rstrip().lstrip(" \t").lower()
    if value.startswith("\n "):
        value = value[1:].lstrip(" \t")
    # The numeric conversion (strtol with base 0) skips all leading whitespace.
    # https://github.com/Debian/apt/blob/2.8.2/apt-pkg/contrib/strutl.cc#L792-L808
    return (value in ("no", "false", "off", "disable", "without")
            or re.fullmatch(r"[+-]?(?:0[xb])?0+", value.lstrip()) is not None)


def rewrite_deb822_stanza(block: str, rewrite_uri: Callable[[str], str]) -> str:
    lines = block.splitlines(keepends=True)
    enabled = deb822_field_lines(lines, "Enabled")
    if enabled and deb822_disabled("".join(lines[i] for i in enabled).partition(":")[2]):
        return block

    removed = False
    retained = False

    def rewrite_token(match: re.Match) -> str:
        nonlocal removed, retained
        uri = rewrite_uri(match[2])
        if not uri:
            removed = True
            return ""
        retained = True
        return match[1] + uri

    # Deleting the last URI on a continuation must not leave a stanza separator.
    for index in deb822_field_lines(lines, "URIs"):
        line = lines[index]
        continuation = line[0].isspace()
        start = 0 if continuation else line.index(":") + 1
        values = re.sub(r"([ \t]*)(\S+)", rewrite_token, line[start:])
        lines[index] = "" if continuation and not values.strip() else line[:start] + values

    if removed and not retained:
        # Keep the original URIs and Signed-By when disabling a whole stanza.
        if not enabled:
            return "Enabled: no\n" + block
        lines = block.splitlines(keepends=True)
        lines[enabled[0]] = "Enabled: no" + ("\n" if lines[enabled[0]].endswith("\n") else "")
        for index in enabled[1:]:
            lines[index] = ""
    return "".join(lines)


def rewrite_source(source: Path, text: str) -> Tuple[str, List[str], bool]:
    """Edit active sources only, preserving keys and source options."""
    archives: List[str] = []
    uses_mirrors = False

    def rewrite_uri(uri: str) -> str:
        nonlocal uses_mirrors
        if is_unused_runner_feed(uri):
            return ""
        if uri == MIRROR_URI:
            uses_mirrors = True
        if is_ubuntu_archive(uri):
            archives.append(uri)
            return MIRROR_URI
        return uri

    if source.suffix == ".sources":
        # Only empty lines separate stanzas. A space or tab continues a field.
        blocks = re.split(r"(^\n)", text, flags=re.MULTILINE)
        for index in range(0, len(blocks), 2):
            blocks[index] = rewrite_deb822_stanza(blocks[index], rewrite_uri)
        return "".join(blocks), archives, uses_mirrors

    def rewrite_deb(match: re.Match) -> str:
        # APT removes paired double quotes when reading a one-line URI.
        uri = re.sub(r'"([^"]*)"', r"\1", match[2])
        rewritten = rewrite_uri(uri)
        if not rewritten:
            return "# " + match.group()
        return match.group() if rewritten == uri else match[1] + rewritten

    rewritten = re.sub(r"^([ \t]*deb(?:-src)?[ \t]+(?:\[[^\]\n]*\][ \t]+)?)(\S+)(?=[ \t])",
                       rewrite_deb, text, flags=re.MULTILINE)
    return rewritten, archives, uses_mirrors


def configure_apt(apt_dir: Path):
    """Support both direct archive URLs and the runner's mirror transport.

    Ubuntu runner images vary by cloud and release. Plan and validate all edits
    before writing, and retain every source's suites, components and Signed-By.
    """
    sources = [apt_dir / "sources.list"]
    source_dir = apt_dir / "sources.list.d"
    sources.extend(sorted(source_dir.glob("*.sources")))
    sources.extend(sorted(source_dir.glob("*.list")))
    changes: Dict[Path, str] = {}
    archives: List[str] = []
    uses_mirrors = False
    for source in sources:
        if not source.is_file():
            continue
        original_source = source.read_text(encoding="utf-8")
        rewritten, direct_archives, existing_mirrors = rewrite_source(source, original_source)
        archives.extend(direct_archives)
        uses_mirrors |= existing_mirrors
        if rewritten != original_source:
            changes[source] = rewritten
    if not uses_mirrors and not archives:
        raise ValueError("No active Ubuntu archive or " + MIRROR_URI + " source found in " + str(apt_dir))

    mirror_file = apt_dir / "apt-mirrors.txt"
    original = mirror_file.read_text(encoding="utf-8") if uses_mirrors or mirror_file.exists() else ""
    mirrors = {
        line.split()[0] for line in original.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    if uses_mirrors and not mirrors:
        raise ValueError("Runner Ubuntu mirror list is empty")
    additions: List[str] = []
    for url, priority in [(url, 0) for url in INDEPENDENT_MIRRORS] + [(url, 1) for url in archives]:
        if url not in mirrors:
            additions.append(f"{url}\tpriority:{priority}\n")
            mirrors.add(url)
    if additions:
        separator = "" if not original or original.endswith("\n") else "\n"
        mirror_file.write_text(original + separator + "".join(additions), encoding="utf-8")
    for source, rewritten in changes.items():
        source.write_text(rewritten, encoding="utf-8")
        print(f"Configured APT sources in {source}")
    config_dir = apt_dir / "apt.conf.d"
    config_dir.mkdir(exist_ok=True)
    # The current runner image writes zz-retries; sort after it so these bounds
    # and strict update error handling are the effective settings.
    (config_dir / APT_CONFIG_NAME).write_text(APT_CONFIG, encoding="utf-8")


if __name__ == "__main__":
    configure_apt(Path("/etc/apt"))
