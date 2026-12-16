#! /usr/bin/env python3
#
# --------------------------------------------------------------------------------
# SPDX-FileCopyrightText: 2024-2025 Martin Jan Köhler and Harald Pretl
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

from dataclasses import dataclass, field
import os
from pathlib import Path
import stat
import tempfile
from typing import *
import unicodedata


@dataclass
class FileValidationResult:
    @dataclass
    class Failure:
        path: Path
        reason: str

    working_files: List[Path] = field(default_factory=list)
    failures: List[Failure] = field(default_factory=list)


def _comparison_key(name: str) -> str:
    """
    :return: the name as far as file systems tell names apart at most: in one case, also as Windows compares
             it (ı as I), in one Unicode normalization, also of compatibility equivalence (ZFS with formKC),
             and without the trailing dots and spaces that Windows drops
    """
    folded = unicodedata.normalize('NFKD', name).upper().casefold()
    return unicodedata.normalize('NFKD', folded).rstrip('. ')


def _names_one_file(directory: Path, first: str, second: str) -> bool:
    """
    :param directory: an existing, resolved one, where files by these names are to be created
    :return: whether its file system takes the names for one file, e.g. in another case on macOS and Windows,
             or in another Unicode normalization on macOS, unlike Linux. Only for names that a file system may
             take for one (see _comparison_key), it is asked by creating a file by the first name, in a new
             directory beside them, which keeps the names as they are, also their length, and looking it up by
             the second. Assumed if that fails, e.g. for a name that is too long, as then the run can't write
             it either
    """
    if first == second:
        return True
    if _comparison_key(first) != _comparison_key(second):
        return False
    try:
        with tempfile.TemporaryDirectory(prefix='.kpex-probe-', dir=directory,
                                         ignore_cleanup_errors=True) as probe_directory:
            probe = Path(probe_directory) / first
            probe.touch(exist_ok=False)
            try:
                return (Path(probe_directory) / second).samefile(probe)
            except FileNotFoundError:
                return False
    except OSError:
        return True


def _nearest_existing(path: Path) -> Optional[Tuple[Path, Tuple[str, ...]]]:
    """
    :param path: a resolved one
    :return: its nearest existing ancestor, or itself, and the names below that; None if not even its root
             exists, e.g. a drive that is not available, which is its own parent
    """
    names: List[str] = []
    # NOTE: os.path.exists, which also takes a name that can't be looked up, e.g. as too long, for none, as
    #       Path.exists only does since Python 3.14
    while not os.path.exists(path):
        if path.parent == path:
            return None
        names.insert(0, path.name)
        path = path.parent
    return path, tuple(names)


def same_file(first: Path, second: Path) -> bool:
    """
    :return: whether the paths name one file: an existing one by any name, e.g. as a hard link, and one to be
             created by the names that its file system doesn't tell apart, e.g. in another case or Unicode
             normalization on macOS (#804)
    """
    # NOTE: resolved, as a directory that doesn't exist yet, created by the writer, is no symbolic link
    first, second = first.resolve(), second.resolve()
    if first == second:
        return True
    if os.path.exists(first) and os.path.exists(second):  # NOTE: see _nearest_existing
        return first.samefile(second)
    first_nearest, second_nearest = _nearest_existing(first), _nearest_existing(second)
    if first_nearest is None or second_nearest is None:
        return False  # NOTE: on a root that is not available, where nothing can be written (see output_alias_problems)
    (first_directory, first_names), (second_directory, second_names) = first_nearest, second_nearest
    if len(first_names) != len(second_names) or not first_directory.samefile(second_directory):
        return False
    # NOTE: the directories below the existing one are created on its file system
    return all(_names_one_file(first_directory, first_name, second_name)
               for first_name, second_name in zip(first_names, second_names))


def write_destination(path: str | Path) -> Path:
    """
    :return: the file that writing the path replaces: in its directory as the OS finds it, following a symbolic
             link before '..', unlike os.path.abspath, and by its own name, as a replacement replaces a symbolic
             link rather than its target (#804)
    """
    path = Path(path).absolute()
    return Path(os.path.realpath(path.parent)) / path.name


def directory_destination(path: str) -> Path:
    """
    :param path: of a directory that a run writes into, which it creates if it doesn't exist yet
    :return: that directory as the OS finds it, following a symbolic link before '..', unlike os.path.abspath,
             and unlike os.path.realpath, which also takes '..' after a file, where the OS finds none (#811)
    :raise ValueError: for an empty path, or if the nearest of it and the paths above it that exists is no
                       directory or can't be looked up, so that the directory can't be created
    """
    if not path:
        raise ValueError('needs a nonempty path')
    nearest = path
    while True:
        try:
            mode = os.stat(nearest).st_mode
            break
        except (FileNotFoundError, NotADirectoryError):
            parent = os.path.dirname(nearest) or os.curdir
            if parent == nearest:
                raise ValueError(f'{nearest} is not available')
            nearest = parent
        except OSError as exc:
            raise ValueError(f"{nearest} can't be looked up: {exc.strerror}") from exc
    if not stat.S_ISDIR(mode):
        raise ValueError(f'{nearest} is no directory')
    return Path(os.path.realpath(path))


def _unavailable_root(path: Path) -> Optional[Path]:
    """
    :return: the root of the path if it doesn't exist, e.g. a drive that is not available, else None
    """
    resolved = path.resolve()
    return Path(resolved.anchor) if _nearest_existing(resolved) is None else None


def output_alias_problems(outputs: Sequence[Tuple[str, Path]], protected: Sequence[Tuple[str, Path]]) -> List[str]:
    """
    :param outputs: the files that a run writes, each by a description that names it, and its path
    :param protected: the files that it must not overwrite, each by a description that names it, and its path
    :return: a problem for each output that is one of these, or an output before it, by any name (see same_file),
             or that lies on a root that is not available, where it can be neither compared nor written
    """
    problems = []
    for index, (description, path) in enumerate(outputs):
        root = _unavailable_root(path)
        if root is not None:
            problems.append(f'{description} lies on {root}, which is not available')
            continue
        problems.extend(f'{description} would overwrite {other_description}'
                        for other_description, other in (*protected, *outputs[:index]) if same_file(path, other))
    return problems


def validate_files(file_paths: List[str | Path],
                   read_bytes: int = 4) -> FileValidationResult:
    """
    :param file_paths: paths to validate
    :param read_bytes: how much bytes to read from the file
    :return: file validation result object, with the paths as Path, also those given as str

    # Example usage
    files = ["file1.txt", "file2.txt", "missing_file.txt"]
    result = validate_files(files)

    print("Working files:", result.working_files)
    print("Failed files:", result.failures)
    """
    result = FileValidationResult()

    for path in map(Path, file_paths):
        if not path.exists():
            result.failures.append(FileValidationResult.Failure(path, "File does not exist"))
            continue
        if not path.is_file():
            result.failures.append(FileValidationResult.Failure(path, "Not a regular file"))
            continue
        try:
            with open(path, "rb") as f:
                f.read(read_bytes)
            result.working_files.append(path)
        except Exception as e:
            result.failures.append(FileValidationResult.Failure(path, f"Unreadable: {e}"))

    return result


