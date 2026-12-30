from __future__ import annotations

import errno
import hashlib
import os
from pathlib import Path

import pytest

from file_dupes import (
    find_duplicates,
    format_size,
    scan_files,
    sha256_file,
)
from file_dupes import core as core_module


def write_file(path: Path, content: bytes, mtime: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def test_scan_files_recurses_includes_all_types_and_filters_special_entries(tmp_path):
    root = tmp_path / "downloads"
    pdf = write_file(root / "report.pdf", b"pdf-data")
    archive = write_file(root / "archive.zip", b"zip-data")
    script = write_file(root / "script.py", b"print(1)")
    readme = write_file(root / "README", b"readme")
    nested = write_file(root / "sub" / "data.bin", b"binary")
    write_file(root / ".DS_Store", b"hidden")
    write_file(root / ".cache" / "cache.bin", b"hidden")
    write_file(root / "empty.txt", b"")
    write_file(root / "movie.mp4.crdownload", b"partial")
    write_file(root / "big.zip.part", b"partial")
    write_file(root / "file.download", b"partial")
    write_file(root / "UPPER.PART", b"partial")

    result = scan_files([root, root, root / "sub"])

    assert result.errors == ()
    assert result.roots == (root.resolve(), (root / "sub").resolve())
    assert {entry.path for entry in result.files} == {
        pdf,
        archive,
        script,
        readme,
        nested,
    }
    assert len(result.files) == 5


def test_scan_files_skips_symlinks(tmp_path):
    root = tmp_path / "downloads"
    real_file = write_file(root / "real.txt", b"real")
    nested_file = write_file(root / "real_dir" / "nested.txt", b"nested")
    try:
        (root / "link.txt").symlink_to(real_file)
        (root / "link_dir").symlink_to(root / "real_dir", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("当前系统不支持创建符号链接")

    result = scan_files([root])

    assert result.errors == ()
    assert {entry.path for entry in result.files} == {real_file, nested_file}


def test_find_duplicates_groups_exact_matches_and_reports_sizes(tmp_path):
    root = tmp_path / "downloads"
    backup = tmp_path / "backup"
    same = b"same-content-123"
    diff_same_size = b"diff-content-456"
    archive = b"zip-content"

    keep = write_file(root / "old" / "report - 副本.pdf", same, mtime=1000)
    later_backup = write_file(backup / "report (1).pdf", same, mtime=2000)
    later_root = write_file(root / "report.pdf", same, mtime=3000)
    write_file(root / "other.pdf", diff_same_size, mtime=1500)
    archive_keep = write_file(root / "archive.zip", archive, mtime=500)
    archive_copy = write_file(backup / "archive.zip", archive, mtime=600)
    unique = write_file(root / "unique.txt", b"unique", mtime=100)
    notes = write_file(root / "notes.txt", b"notes", mtime=100)
    write_file(root / "empty1.txt", b"")
    write_file(backup / "empty2.txt", b"")
    write_file(root / ".hidden-copy", same, mtime=10)
    write_file(root / "partial.zip.part", archive, mtime=20)

    report = find_duplicates([root, backup])

    expected_scanned = 8
    expected_bytes = (
        len(same) * 3
        + len(diff_same_size)
        + len(archive) * 2
        + len(b"unique")
        + len(b"notes")
    )
    assert report.scanned_count == expected_scanned
    assert report.scanned_bytes == expected_bytes
    assert report.errors == ()
    assert len(report.groups) == 2

    first, second = report.groups
    assert first.sha256 == hashlib.sha256(same).hexdigest()
    assert first.size == len(same)
    assert first.keep.path == keep
    assert [entry.path for entry in first.duplicates] == [later_backup, later_root]
    assert first.redundant_count == 2
    assert first.total_bytes == len(same) * 3
    assert first.redundant_bytes == len(same) * 2

    assert second.sha256 == hashlib.sha256(archive).hexdigest()
    assert second.size == len(archive)
    assert second.keep.path == archive_keep
    assert [entry.path for entry in second.duplicates] == [archive_copy]
    assert second.redundant_count == 1
    assert second.total_bytes == len(archive) * 2
    assert second.redundant_bytes == len(archive)

    assert report.duplicate_file_count == 5
    assert report.extra_copy_count == 3
    assert report.duplicate_total_bytes == len(same) * 3 + len(archive) * 2
    assert report.redundant_bytes == len(same) * 2 + len(archive)
    assert unique.exists()
    assert notes.exists()


def test_keep_tie_breaks_prefer_shorter_filename_then_shorter_path(tmp_path):
    root = tmp_path / "files"

    report_copy = write_file(root / "report (1).pdf", b"report-bytes", mtime=5000)
    report_plain = write_file(root / "report.pdf", b"report-bytes", mtime=5000)
    short_path = write_file(root / "x" / "file.txt", b"path-bytes", mtime=5000)
    long_path = write_file(root / "yy" / "file.txt", b"path-bytes", mtime=5000)
    alpha = write_file(root / "a.txt", b"alpha-bytes", mtime=5000)
    beta = write_file(root / "b.txt", b"alpha-bytes", mtime=5000)

    report = find_duplicates([root])

    keeps = {group.keep.path for group in report.groups}
    assert report_plain in keeps
    assert report_copy not in keeps
    assert short_path in keeps
    assert long_path not in keeps
    assert alpha in keeps
    assert beta not in keeps


def test_groups_are_sorted_by_redundant_bytes_then_total_bytes(tmp_path):
    root = tmp_path / "files"
    for index in range(2):
        write_file(root / f"a_{index}.bin", b"a" * 100)
    for index in range(4):
        write_file(root / f"b_{index}.bin", b"b" * 30)
    for index in range(3):
        write_file(root / f"c_{index}.bin", b"c" * 50)

    report = find_duplicates([root])

    assert [group.redundant_bytes for group in report.groups] == [100, 100, 90]
    assert [group.total_bytes for group in report.groups] == [200, 150, 120]
    assert [group.size for group in report.groups] == [100, 50, 30]


def test_sha256_file_known_vector(tmp_path):
    path = write_file(tmp_path / "hello.bin", b"hello")
    assert sha256_file(path) == (
        "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
    )


def test_no_duplicates_and_empty_folder(tmp_path):
    root = tmp_path / "files"
    write_file(root / "a.txt", b"one")
    write_file(root / "b.txt", b"two-two")

    report = find_duplicates([root])

    assert report.scanned_count == 2
    assert report.groups == ()
    assert report.duplicate_file_count == 0
    assert report.extra_copy_count == 0
    assert report.duplicate_total_bytes == 0
    assert report.redundant_bytes == 0
    assert report.errors == ()

    empty = tmp_path / "empty"
    empty.mkdir()
    empty_report = find_duplicates([empty])
    assert empty_report.scanned_count == 0
    assert empty_report.scanned_bytes == 0
    assert empty_report.groups == ()
    assert empty_report.errors == ()


def test_missing_and_non_directory_roots(tmp_path):
    with pytest.raises(FileNotFoundError):
        find_duplicates([tmp_path / "missing"])

    file_path = write_file(tmp_path / "file.txt", b"x")
    with pytest.raises(NotADirectoryError):
        find_duplicates([file_path])


@pytest.mark.parametrize(
    ("num_bytes", "expected"),
    [
        (0, "0 B"),
        (1023, "1023 B"),
        (1024, "1.0 KB"),
        (1536, "1.5 KB"),
        (1024**2, "1.0 MB"),
        (1024**3, "1.0 GB"),
        (1024**4, "1.0 TB"),
    ],
)
def test_format_size(num_bytes, expected):
    assert format_size(num_bytes) == expected


def test_scan_is_read_only(tmp_path):
    root = tmp_path / "downloads"
    write_file(root / "a.txt", b"same", mtime=1000)
    write_file(root / "nested" / "b.txt", b"same", mtime=2000)
    write_file(root / "c.txt", b"unique", mtime=3000)
    write_file(root / ".hidden", b"same", mtime=500)

    def snapshot() -> tuple[list[str], dict[str, tuple[bytes, int]]]:
        entries = sorted(str(path.relative_to(root)) for path in root.rglob("*"))
        files = {
            str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in sorted(root.rglob("*"))
            if path.is_file()
        }
        return entries, files

    before = snapshot()
    report = find_duplicates([root])
    after = snapshot()

    assert len(report.groups) == 1
    assert before == after


def test_hash_errors_are_reported_and_skipped(tmp_path, monkeypatch):
    root = tmp_path / "files"
    first = write_file(root / "a.bin", b"AAAA")
    write_file(root / "b.bin", b"AAAA")
    real_sha256 = core_module.sha256_file

    def fake_sha256(path: Path) -> str:
        if path == first:
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real_sha256(path)

    monkeypatch.setattr(core_module, "sha256_file", fake_sha256)

    report = find_duplicates([root])

    assert report.groups == ()
    assert report.scanned_count == 2
    assert len(report.errors) == 1
    assert report.errors[0].path == first
    assert "Permission denied" in report.errors[0].reason
