"""只读重复文件扫描的核心逻辑。"""

from __future__ import annotations

import errno
import hashlib
import os
import stat
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

IN_PROGRESS_SUFFIXES = (".crdownload", ".part", ".download")
HASH_CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class FileEntry:
    path: Path
    size: int
    mtime: float


@dataclass(frozen=True)
class ScanError:
    path: Path
    reason: str


@dataclass(frozen=True)
class ScanResult:
    roots: tuple[Path, ...]
    files: tuple[FileEntry, ...]
    errors: tuple[ScanError, ...]


@dataclass(frozen=True)
class DuplicateGroup:
    sha256: str
    size: int
    files: tuple[FileEntry, ...]

    @property
    def keep(self) -> FileEntry:
        """建议保留的一份：修改时间最早；并列时文件名更短、路径更短优先。"""
        return self.files[0]

    @property
    def duplicates(self) -> tuple[FileEntry, ...]:
        return self.files[1:]

    @property
    def redundant_count(self) -> int:
        return len(self.files) - 1

    @property
    def total_bytes(self) -> int:
        """整组文件占用的总空间（含建议保留的一份）。"""
        return self.size * len(self.files)

    @property
    def redundant_bytes(self) -> int:
        """组内多余副本占用的空间。"""
        return self.size * self.redundant_count


@dataclass(frozen=True)
class DuplicateReport:
    roots: tuple[Path, ...]
    scanned_count: int
    scanned_bytes: int
    groups: tuple[DuplicateGroup, ...]
    errors: tuple[ScanError, ...]

    @property
    def duplicate_file_count(self) -> int:
        return sum(len(group.files) for group in self.groups)

    @property
    def extra_copy_count(self) -> int:
        return sum(group.redundant_count for group in self.groups)

    @property
    def duplicate_total_bytes(self) -> int:
        return sum(group.total_bytes for group in self.groups)

    @property
    def redundant_bytes(self) -> int:
        return sum(group.redundant_bytes for group in self.groups)


def format_size(num_bytes: int) -> str:
    """把字节数格式化为便于阅读的单位。"""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    value = float(num_bytes)
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024.0
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}"
    return f"{num_bytes} B"


def sha256_file(path: Path) -> str:
    """分块计算文件完整内容的 SHA-256。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(HASH_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_roots(folders: Sequence[str | Path]) -> tuple[Path, ...]:
    roots: list[Path] = []
    seen: set[Path] = set()

    for folder in folders:
        root = Path(folder).expanduser()
        if not root.exists():
            raise FileNotFoundError(errno.ENOENT, "文件夹不存在", str(root))
        if not root.is_dir():
            raise NotADirectoryError(errno.ENOTDIR, "路径不是文件夹", str(root))
        resolved = root.resolve()
        if resolved not in seen:
            seen.add(resolved)
            roots.append(resolved)

    return tuple(roots)


def scan_files(folders: Sequence[str | Path]) -> ScanResult:
    """只读递归扫描普通文件；跳过隐藏项、符号链接、0 字节文件和未完成下载。"""
    roots = _normalize_roots(folders)
    files: list[FileEntry] = []
    errors: list[ScanError] = []
    seen_paths: set[str] = set()

    for root in roots:
        def on_walk_error(error: OSError, current_root: Path = root) -> None:
            error_path = Path(error.filename) if error.filename else current_root
            errors.append(
                ScanError(path=error_path, reason=error.strerror or str(error))
            )

        for dirpath, dirnames, filenames in os.walk(
            root,
            topdown=True,
            onerror=on_walk_error,
            followlinks=False,
        ):
            current_dir = Path(dirpath)

            kept_dirs: list[str] = []
            for dirname in sorted(dirnames):
                if dirname.startswith("."):
                    continue
                candidate_dir = current_dir / dirname
                if candidate_dir.is_symlink():
                    continue
                kept_dirs.append(dirname)
            dirnames[:] = kept_dirs

            for filename in sorted(filenames):
                if filename.startswith("."):
                    continue
                if filename.lower().endswith(IN_PROGRESS_SUFFIXES):
                    continue

                path = current_dir / filename
                if path.is_symlink():
                    continue

                key = str(path)
                if key in seen_paths:
                    continue

                try:
                    file_stat = path.stat(follow_symlinks=False)
                except OSError as exc:
                    errors.append(
                        ScanError(path=path, reason=exc.strerror or str(exc))
                    )
                    continue

                if not stat.S_ISREG(file_stat.st_mode):
                    continue
                if file_stat.st_size == 0:
                    continue

                seen_paths.add(key)
                files.append(
                    FileEntry(
                        path=path,
                        size=file_stat.st_size,
                        mtime=file_stat.st_mtime,
                    )
                )

    return ScanResult(roots=roots, files=tuple(files), errors=tuple(errors))


def _keep_sort_key(entry: FileEntry) -> tuple[float, int, int, str]:
    return (
        entry.mtime,
        len(entry.path.name),
        len(str(entry.path)),
        str(entry.path),
    )


def find_duplicates(folders: Sequence[str | Path]) -> DuplicateReport:
    """扫描并找出内容完全相同的文件组，全程只读。"""
    scan = scan_files(folders)
    errors = list(scan.errors)

    by_size: dict[int, list[FileEntry]] = defaultdict(list)
    for entry in scan.files:
        by_size[entry.size].append(entry)

    groups: list[DuplicateGroup] = []

    for size, candidates in by_size.items():
        if len(candidates) < 2:
            continue

        by_digest: dict[str, list[FileEntry]] = defaultdict(list)
        for entry in candidates:
            try:
                digest = sha256_file(entry.path)
            except OSError as exc:
                errors.append(
                    ScanError(path=entry.path, reason=exc.strerror or str(exc))
                )
                continue
            by_digest[digest].append(entry)

        for digest, matched in by_digest.items():
            if len(matched) < 2:
                continue
            ordered_files = tuple(sorted(matched, key=_keep_sort_key))
            groups.append(
                DuplicateGroup(sha256=digest, size=size, files=ordered_files)
            )

    groups.sort(
        key=lambda group: (
            -group.redundant_bytes,
            -group.total_bytes,
            -group.size,
            group.sha256,
        )
    )

    return DuplicateReport(
        roots=scan.roots,
        scanned_count=len(scan.files),
        scanned_bytes=sum(entry.size for entry in scan.files),
        groups=tuple(groups),
        errors=tuple(errors),
    )
