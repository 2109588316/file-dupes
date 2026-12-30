"""只读重复文件扫描命令行小工具。"""

from .core import (
    DuplicateGroup,
    DuplicateReport,
    FileEntry,
    ScanError,
    ScanResult,
    find_duplicates,
    format_size,
    scan_files,
    sha256_file,
)

__all__ = [
    "DuplicateGroup",
    "DuplicateReport",
    "FileEntry",
    "ScanError",
    "ScanResult",
    "find_duplicates",
    "format_size",
    "scan_files",
    "sha256_file",
]

__version__ = "0.1.0"
