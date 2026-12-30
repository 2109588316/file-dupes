from __future__ import annotations

import errno
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from file_dupes import format_size
from file_dupes import core as core_module
from file_dupes.cli import main

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"


def write_file(path: Path, content: bytes, mtime: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def snapshot_tree(root: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def run_module(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(SRC_DIR), env.get("PYTHONPATH", "")) if part
    )
    return subprocess.run(
        [sys.executable, "-m", "file_dupes", *args],
        text=True,
        encoding="utf-8",
        capture_output=True,
        cwd=ROOT,
        env=env,
        check=False,
        stdin=subprocess.DEVNULL,
    )


def test_module_entrypoint_lists_groups_and_sizes_without_changes(tmp_path):
    root = tmp_path / "downloads"
    same = b"same-content-123"
    archive = b"zip-content"
    keep_report = write_file(root / "报告.pdf", same, mtime=1000)
    backup_report = write_file(root / "备份" / "报告 (1).pdf", same, mtime=2000)
    old_report = write_file(root / "备份" / "old" / "报告.pdf", same, mtime=3000)
    keep_archive = write_file(root / "archive.zip", archive, mtime=500)
    backup_archive = write_file(root / "archive (1).zip", archive, mtime=600)
    write_file(root / "unique.txt", b"unique", mtime=700)
    write_file(root / "partial.zip.part", archive, mtime=800)
    write_file(root / ".hidden", same, mtime=900)
    before = snapshot_tree(root)

    result = run_module(str(root))

    assert result.returncode == 0
    assert result.stderr == ""
    assert "重复文件扫描结果（只读，不会删除、移动或修改任何文件）" in result.stdout
    assert "扫描文件：6 个（共 76 B）" in result.stdout
    assert "建议保留规则：修改时间最早；并列时文件名更短、路径更短优先" in result.stdout
    assert "发现 2 组重复文件：涉及 5 个文件，重复组共占 70 B，其中多余副本 3 个、占 43 B" in result.stdout
    assert "本组共占 48 B（3 份 × 16 B），其中多余副本 2 份、占 32 B" in result.stdout
    assert "本组共占 22 B（2 份 × 11 B），其中多余副本 1 份、占 11 B" in result.stdout
    assert f"[建议保留] {keep_report}" in result.stdout
    assert f"[重复副本] {backup_report}" in result.stdout
    assert f"[重复副本] {old_report}" in result.stdout
    assert f"[建议保留] {keep_archive}" in result.stdout
    assert f"[重复副本] {backup_archive}" in result.stdout
    assert (
        "提示：本工具只读扫描，只列出重复组和建议保留副本，不会删除、移动或修改任何文件。"
        in result.stdout
    )
    assert snapshot_tree(root) == before


def test_default_report_details(tmp_path, capsys):
    root = tmp_path / "downloads"
    same = b"same-photo-bytes"
    keep = write_file(root / "old" / "报告 - 副本.pdf", same, mtime=1000)
    middle = write_file(root / "报告 (1).pdf", same, mtime=2000)
    later = write_file(root / "报告.pdf", same, mtime=3000)
    write_file(root / "other.pdf", b"diff-photo-bytes", mtime=1500)
    write_file(root / "unique.txt", b"unique", mtime=1500)
    before = snapshot_tree(root)

    exit_code = main([str(root)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""
    out = captured.out
    total_bytes = len(same) * 4 + len(b"unique")
    keep_time = datetime.fromtimestamp(1000).strftime("%Y-%m-%d %H:%M:%S")
    middle_time = datetime.fromtimestamp(2000).strftime("%Y-%m-%d %H:%M:%S")
    later_time = datetime.fromtimestamp(3000).strftime("%Y-%m-%d %H:%M:%S")

    assert "扫描文件夹：\n  " + str(root.resolve()) in out
    assert f"扫描文件：5 个（共 {format_size(total_bytes)}）" in out
    assert "发现 1 组重复文件：涉及 3 个文件，重复组共占 48 B，其中多余副本 2 个、占 32 B" in out
    assert "第 1 组：3 份相同文件，每份 16 B" in out
    assert "  本组共占 48 B（3 份 × 16 B），其中多余副本 2 份、占 32 B" in out
    assert "  SHA-256：" in out
    assert f"  [建议保留] {keep}（修改时间 {keep_time}）" in out
    assert f"  [重复副本] {middle}（修改时间 {middle_time}）" in out
    assert f"  [重复副本] {later}（修改时间 {later_time}）" in out
    assert out.count("[建议保留]") == 1
    assert out.count("[重复副本]") == 2
    assert snapshot_tree(root) == before


def test_shorter_filename_is_preferred_when_mtime_is_equal(tmp_path, capsys):
    root = tmp_path / "downloads"
    plain = write_file(root / "报告.pdf", b"same", mtime=5000)
    copy = write_file(root / "报告 (1).pdf", b"same", mtime=5000)

    assert main([str(root)]) == 0
    out = capsys.readouterr().out

    assert f"  [建议保留] {plain}（修改时间" in out
    assert f"  [重复副本] {copy}（修改时间" in out


def test_no_duplicates_and_empty_folder(tmp_path, capsys):
    root = tmp_path / "files"
    write_file(root / "a.txt", b"one")
    write_file(root / "b.txt", b"two-two")

    assert main([str(root)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "扫描文件：2 个" in captured.out
    assert "没有发现重复文件。" in captured.out
    assert "[建议保留]" not in captured.out

    empty = tmp_path / "empty"
    empty.mkdir()
    assert main([str(empty)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "扫描文件：0 个（共 0 B）" in captured.out
    assert "没有发现重复文件。" in captured.out


def test_multiple_folders_and_repeated_root(tmp_path, capsys):
    first_root = tmp_path / "downloads"
    second_root = tmp_path / "backup"
    write_file(first_root / "a.bin", b"same")
    write_file(second_root / "nested" / "b.bin", b"same")

    exit_code = main([str(first_root), str(second_root), str(first_root)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""
    assert "扫描文件：2 个" in captured.out
    assert "发现 1 组重复文件：涉及 2 个文件，重复组共占 8 B，其中多余副本 1 个、占 4 B" in captured.out


def test_hash_warning_is_printed_to_stderr(tmp_path, monkeypatch, capsys):
    root = tmp_path / "files"
    first = write_file(root / "a.bin", b"AAAA")
    write_file(root / "b.bin", b"AAAA")
    real_sha256 = core_module.sha256_file

    def fake_sha256(path: Path) -> str:
        if path == first:
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return real_sha256(path)

    monkeypatch.setattr(core_module, "sha256_file", fake_sha256)

    exit_code = main([str(root)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "扫描提醒：有 1 项无法读取，已跳过：" in captured.err
    assert f"{first}：Permission denied" in captured.err
    assert "无法读取的项目：1 项（已跳过，见 stderr 提醒）" in captured.out
    assert "扫描文件：2 个" in captured.out
    assert "没有发现重复文件。" in captured.out


def test_missing_folder(tmp_path, capsys):
    exit_code = main([str(tmp_path / "missing")])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert "文件夹不存在" in captured.err


def test_path_is_not_folder(tmp_path, capsys):
    file_path = write_file(tmp_path / "file.txt", b"x")

    exit_code = main([str(file_path)])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert "路径不是文件夹" in captured.err


def test_no_folders_argument(capsys):
    with pytest.raises(SystemExit) as exc_info:
        main([])

    captured = capsys.readouterr()
    assert exc_info.value.code == 2
    assert "usage: file-dupes" in captured.err


def test_help(capsys):
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    captured = capsys.readouterr()
    assert exc_info.value.code == 0
    assert "usage: file-dupes" in captured.out
    assert "FOLDER" in captured.out
    assert "不会删除" in captured.out
