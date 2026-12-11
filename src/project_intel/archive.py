"""
Safe repository-archive reading (Phase 5, Mode B): .zip, .tar, .tar.gz.

Nothing is extracted to disk. Entries are read in memory, one at a time,
and handed to the snapshot builder, so "extraction outside the workspace"
is impossible by construction. Every entry is validated first:

- path: relative, '/'-separated, no '..', no absolute or drive paths, no
  backslashes, no NUL/control characters, bounded length;
- type: regular files only; symlinks, hard links, devices, FIFOs are
  rejected (the whole archive, not silently skipped: they are suspicious);
- size: per-entry cap, total uncompressed cap, entry-count cap, and a
  compression-ratio cap; reads are bounded even if headers lie (ZIP bombs).

A single common top-level directory (e.g. "repo-<sha>/") is stripped.
"""

import io
import posixpath
import re
import stat
import tarfile
import unicodedata
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import IO

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
GZIP_MAGIC, ZIP_MAGIC = b"\x1f\x8b", b"PK\x03\x04"


class ArchiveError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ArchiveLimits:
    max_archive_bytes: int
    max_entries: int
    max_entry_bytes: int
    max_total_bytes: int
    max_ratio: int


@dataclass(frozen=True)
class ArchiveEntry:
    path: str
    data: bytes | None  # None: larger than the per-file limit (recorded in the inventory, content not read)
    size: int


def detect_format(data: bytes) -> str:
    if data.startswith(ZIP_MAGIC):
        return "zip"
    if data.startswith(GZIP_MAGIC):
        return "tar.gz"
    if len(data) > 262 and data[257:262] == b"ustar":
        return "tar"
    raise ArchiveError("UNSUPPORTED_ARCHIVE", "Upload a .zip, .tar or .tar.gz archive.")


def safe_path(name: str) -> str:
    name = unicodedata.normalize("NFC", name)
    if not name or len(name) > 500 or "\\" in name or _CONTROL.search(name):
        raise ArchiveError("UNSAFE_PATH", "The archive contains an unsafe path.")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise ArchiveError("UNSAFE_PATH", "The archive contains an absolute path.")
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts) or not parts:
        raise ArchiveError("UNSAFE_PATH", "The archive contains a path that escapes its root.")
    normalized = posixpath.normpath("/".join(parts))
    if normalized.startswith(".."):
        raise ArchiveError("UNSAFE_PATH", "The archive contains a path that escapes its root.")
    return normalized


def _strip_common_root(entries: list[ArchiveEntry]) -> list[ArchiveEntry]:
    roots = {e.path.split("/", 1)[0] for e in entries}
    if len(roots) == 1 and all("/" in e.path for e in entries):
        return [ArchiveEntry(e.path.split("/", 1)[1], e.data, e.size) for e in entries]
    return entries


def read_archive(
    data: bytes, limits: ArchiveLimits, *, strip_root: bool = True, check: Callable[[], None] | None = None
) -> list[ArchiveEntry]:
    if len(data) > limits.max_archive_bytes:
        raise ArchiveError("ARCHIVE_TOO_LARGE", f"The archive exceeds {limits.max_archive_bytes} bytes.")
    fmt = detect_format(data)
    entries = list(_zip_entries(data, limits, check) if fmt == "zip" else _tar_entries(data, fmt, limits, check))
    seen: set[str] = set()
    for e in entries:
        if e.path in seen:
            raise ArchiveError("DUPLICATE_PATH", "The archive contains the same path twice.")
        seen.add(e.path)
    return _strip_common_root(entries) if strip_root else entries


class _Budget:
    def __init__(self, limits: ArchiveLimits, compressed_total: int, check: Callable[[], None] | None = None):
        self.check = check
        self.limits, self.total, self.count = limits, 0, 0
        self.compressed_total = max(compressed_total, 1)

    def entry(self) -> None:
        if self.check:
            self.check()
        self.count += 1
        if self.count > self.limits.max_entries:
            raise ArchiveError("TOO_MANY_ENTRIES", f"The archive has more than {self.limits.max_entries} entries.")

    def add(self, n: int) -> None:
        if self.check:
            self.check()
        self.total += n
        if self.total > self.limits.max_total_bytes:
            raise ArchiveError("UNCOMPRESSED_TOO_LARGE", "The archive expands beyond the allowed total size.")
        if self.total > self.compressed_total * self.limits.max_ratio and self.total > 1024 * 1024:
            raise ArchiveError("COMPRESSION_RATIO_EXCEEDED", "The archive's compression ratio is suspicious.")


def _read_bounded(stream: IO[bytes], limit: int, budget: _Budget) -> tuple[bytes | None, int]:
    """
    Streams the entry in 64 KiB chunks, charging the budget for every byte actually
    decompressed (headers can lie). Content above `limit` is dropped (None), but
    the true size is still measured, bounded by the total and ratio budgets.
    """
    chunks: list[bytes] = []
    size, keep = 0, True
    while chunk := stream.read(65536):
        size += len(chunk)
        budget.add(len(chunk))
        if keep and size > limit:
            keep, chunks = False, []
        elif keep:
            chunks.append(chunk)
    return (b"".join(chunks) if keep else None), size


def _zip_entries(data: bytes, limits: ArchiveLimits, check: Callable[[], None] | None = None) -> Iterator[ArchiveEntry]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ArchiveError("CORRUPT_ARCHIVE", "The zip archive is corrupt.") from None
    budget = _Budget(limits, len(data), check)
    with archive:
        for info in archive.infolist():
            budget.entry()
            path = safe_path(info.filename.rstrip("/") if info.is_dir() else info.filename)
            if info.is_dir():
                continue
            file_type = stat.S_IFMT((info.external_attr >> 16) & 0xFFFF)
            if file_type and file_type != stat.S_IFREG:  # no type bits (common): a regular file
                raise ArchiveError("UNSAFE_ENTRY", "The archive contains a link or special file.")
            if info.flag_bits & 0x1:
                raise ArchiveError("ENCRYPTED_ENTRY", "Encrypted archive entries are not supported.")
            try:
                with archive.open(info) as stream:
                    content, size = _read_bounded(stream, limits.max_entry_bytes, budget)
            except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError):
                raise ArchiveError("CORRUPT_ARCHIVE", "An archive entry could not be read.") from None
            yield ArchiveEntry(path, content, size)


def _tar_entries(
    data: bytes, fmt: str, limits: ArchiveLimits, check: Callable[[], None] | None = None
) -> Iterator[ArchiveEntry]:
    try:
        archive = tarfile.open(fileobj=io.BytesIO(data), mode="r:gz" if fmt == "tar.gz" else "r:")
    except (tarfile.TarError, EOFError, OSError):
        raise ArchiveError("CORRUPT_ARCHIVE", "The tar archive is corrupt.") from None
    budget = _Budget(limits, len(data), check)
    with archive:
        try:
            for member in archive:  # streams headers; never extractall
                budget.entry()
                path = safe_path(member.name.rstrip("/"))
                if member.isdir():
                    continue
                if not member.isreg():
                    raise ArchiveError("UNSAFE_ENTRY", "The archive contains a link or special file.")
                stream = archive.extractfile(member)
                if stream is None:
                    raise ArchiveError("UNSAFE_ENTRY", "An archive entry could not be read.")
                with stream:
                    content, size = _read_bounded(stream, limits.max_entry_bytes, budget)
                yield ArchiveEntry(path, content, size)
        except (tarfile.TarError, EOFError, OSError, ValueError):
            raise ArchiveError("CORRUPT_ARCHIVE", "The tar archive is corrupt.") from None
