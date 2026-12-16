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


import contextlib
import os
from pathlib import Path
import stat
from typing import *


# NOTE: on POSIX, where the permissions of a directory apply to anyone but root
LISTING_CAN_BE_DENIED = os.name == 'posix' and os.geteuid() != 0


@contextlib.contextmanager
def without_listing(directory: Path) -> Iterator[None]:
    """
    Lets its owner create and open files in the directory, but not list them (mode 0300), until the context ends
    (see LISTING_CAN_BE_DENIED)
    """
    mode = stat.S_IMODE(directory.stat().st_mode)
    directory.chmod(0o300)
    try:
        yield
    finally:
        directory.chmod(mode)


def file_system_identifies(directory: Path, first: str, second: str) -> Optional[bool]:
    """
    :param directory: an existing, writable one, without files by these names
    :return: whether its file system takes the names for one file, e.g. in another case on macOS and Windows,
             unlike Linux: found by creating a file by the first name and looking it up by the second; None if it
             rejects either name, e.g. as too long
    """
    probe = directory / first
    try:
        probe.touch(exist_ok=False)
    except OSError:
        return None
    try:
        return (directory / second).samefile(probe)
    except FileNotFoundError:
        return False
    except OSError:
        return None
    finally:
        probe.unlink()


def directory_the_os_creates(root: Path, spelling: str) -> Optional[Path]:
    """
    :param root: the directory that the spelling is relative to, which this changes as os.makedirs does
    :return: the directory in which the OS creates a file by the spelling, once os.makedirs created that directory
             by it, relative to the root; None if os.makedirs can't create it
    """
    probe = f'probe-{os.getpid()}'
    with contextlib.chdir(root):
        try:
            os.makedirs(spelling, exist_ok=True)
        except OSError:
            return None
        with open(os.path.join(spelling, probe), 'x', encoding='utf-8'):
            pass
    # NOTE: without following symbolic links, so that it is found where it is
    found = [Path(directory) for directory, _, files in os.walk(root) if probe in files]
    assert len(found) == 1, found
    (found[0] / probe).unlink()
    return found[0].relative_to(root)


def file_tree(root: Path) -> Dict[Path, Optional[bytes]]:
    """
    :return: what lies below the root, without following symbolic links, by the path relative to it: the bytes
             of each file, None for a directory or a symbolic link
    """
    tree = {}
    for directory, directories, files in os.walk(root):
        for name in (*directories, *files):
            path = Path(directory, name)
            tree[path.relative_to(root)] = None if path.is_symlink() or not path.is_file() else path.read_bytes()
    return tree
