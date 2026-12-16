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
from typing import *


@dataclass
class FileValidationResult:
    @dataclass
    class Failure:
        path: Path
        reason: str

    working_files: List[Path] = field(default_factory=list)
    failures: List[Failure] = field(default_factory=list)


def ignores_case(directory: Path) -> bool:
    """
    :param directory: an existing, resolved one
    :return: whether its file system takes names that differ only in case for one file, as by default on macOS
             and Windows, unlike Linux. Probed with the name of the directory, or of its nearest parent that has
             a case, in the other case, without writing: so the file system of the directory that contains it.
             Assumed if no name has a case
    """
    for existing in (directory, *directory.parents):
        other_case = existing.name.swapcase()
        if other_case != existing.name:
            other = existing.with_name(other_case)
            return other.exists() and other.samefile(existing)
    return True


def _nearest_existing(path: Path) -> Optional[Tuple[Path, Tuple[str, ...]]]:
    """
    :param path: a resolved one
    :return: its nearest existing ancestor, or itself, and the names below that; None if not even its root
             exists, e.g. a drive that is not available, which is its own parent
    """
    names: List[str] = []
    while not path.exists():
        if path.parent == path:
            return None
        names.insert(0, path.name)
        path = path.parent
    return path, tuple(names)


def same_file(first: Path, second: Path) -> bool:
    """
    :return: whether the paths name one file: an existing one by any name, e.g. as a hard link, and one to be
             created by the names that its file system doesn't tell apart, e.g. in another case on macOS (#804)
    """
    # NOTE: resolved, as a directory that doesn't exist yet, created by the writer, is no symbolic link
    first, second = first.resolve(), second.resolve()
    if first == second:
        return True
    if first.exists() and second.exists():
        return first.samefile(second)
    first_nearest, second_nearest = _nearest_existing(first), _nearest_existing(second)
    if first_nearest is None or second_nearest is None:
        return False  # NOTE: on a root that is not available, where nothing can be written (see output_alias_problems)
    (first_directory, first_names), (second_directory, second_names) = first_nearest, second_nearest
    if len(first_names) != len(second_names) or not first_directory.samefile(second_directory):
        return False
    if ignores_case(first_directory):
        return [name.casefold() for name in first_names] == [name.casefold() for name in second_names]
    return first_names == second_names


def write_destination(path: str | Path) -> Path:
    """
    :return: the file that writing the path replaces: in its directory as the OS finds it, following a symbolic
             link before '..', unlike os.path.abspath, and by its own name, as a replacement replaces a symbolic
             link rather than its target (#804)
    """
    path = Path(path).absolute()
    return Path(os.path.realpath(path.parent)) / path.name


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


