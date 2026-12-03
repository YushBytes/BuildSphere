"""Filesystem containment primitives in src/security.py (Windows and POSIX semantics, links)."""
import os
from pathlib import Path

import pytest

from src.security import UnsafePathError, contained_path, validate_relative_path

ESCAPE_PATHS = [
    "../escaped.txt",
    "../../escaped.txt",
    "a/../../escaped.txt",
    "..\\escaped.txt",              # Windows separator, must be caught on POSIX too
    "a\\..\\..\\escaped.txt",
    "/etc/escaped.txt",             # POSIX absolute
    "\\escaped.txt",                # Windows root-relative
    "C:\\escaped.txt",              # drive absolute
    "C:escaped.txt",                # drive relative
    "\\\\server\\share\\escaped.txt",  # UNC
    "file.txt:stream",              # NTFS alternate data stream
    "a/./b.txt",
    "a//b.txt",
    "",
    "bad\x00name.txt",
    "nul.txt",                      # Windows reserved device
    "COM1",
    "dir./x.txt",                   # Windows strips trailing dots -> aliasing
    "dir /x.txt",
]


def _make_dir_link(link: Path, target: Path) -> None:
    """Directory symlink, or a junction on Windows when symlinks need privileges."""
    try:
        os.symlink(target, link, target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
        return
    pytest.skip("Cannot create directory links in this environment")


# ── validate_relative_path / contained_path ────────────────────────────────

@pytest.mark.parametrize("bad", ESCAPE_PATHS)
def test_validate_relative_path_rejects_unsafe(bad):
    with pytest.raises(UnsafePathError):
        validate_relative_path(bad)


@pytest.mark.parametrize("good", [
    "prisma/schema.prisma",
    "src/app/api/bookings/route.ts",
    "src/app/api/items/[id]/route.ts",
    "src/components/LoginButton.tsx",
    ".env.example",
])
def test_validate_relative_path_accepts_project_files(good):
    assert str(validate_relative_path(good)) == good


def test_contained_path_rejects_symlinked_directory_escape(tmp_path):
    root = tmp_path / "project"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    _make_dir_link(root / "src", outside)

    with pytest.raises(UnsafePathError):
        contained_path(root, "src/evil.txt")


# ── write_project ───────────────────────────────────────────────────────────


# ── Tenant workspaces and atomic writes (src/platform/workspace.py) ───────────

ORG = "11111111-1111-4111-8111-111111111111"
PROJ = "22222222-2222-4222-8222-222222222222"
RUN = "33333333-3333-4333-8333-333333333333"


def test_workspaces_are_keyed_only_by_validated_uuids(tmp_path):
    from src.platform.workspace import project_root, run_workspace

    run_dir = run_workspace(tmp_path, ORG, PROJ, RUN)
    assert run_dir.relative_to(tmp_path.resolve()).parts == ("orgs", ORG, "projects", PROJ, "runs", RUN)
    assert project_root(tmp_path, ORG, PROJ) != project_root(tmp_path, ORG, RUN)
    for bad in ("../" + ORG, "boom-run-x", "abcdef12-3456-4789-8abc-def012345678".upper(), "", "nul"):
        with pytest.raises(UnsafePathError):
            run_workspace(tmp_path, ORG, PROJ, bad)


def test_atomic_write_replaces_content_and_leaves_no_temp_files(tmp_path):
    from src.platform.workspace import read_file_contained, write_file_atomic

    write_file_atomic(tmp_path, "a/b.json", b"one")
    path = write_file_atomic(tmp_path, "a/b.json", b"two")
    assert path.read_bytes() == b"two"
    assert read_file_contained(tmp_path, "a/b.json", max_bytes=10) == b"two"
    assert [p.name for p in (tmp_path / "a").iterdir()] == ["b.json"]
    with pytest.raises(UnsafePathError):
        read_file_contained(tmp_path, "a/b.json", max_bytes=2)


@pytest.mark.parametrize("bad", ["../x", r"..\x", "/etc/x", r"C:\x", "a/../../x"])
def test_atomic_write_rejects_escapes(tmp_path, bad):
    from src.platform.workspace import write_file_atomic

    base = tmp_path / "ws"
    with pytest.raises(UnsafePathError):
        write_file_atomic(base, bad, b"x")
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


def test_atomic_write_refuses_hardlinked_target(tmp_path):
    from src.platform.workspace import write_file_atomic

    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"secret")
    base = tmp_path / "ws"
    base.mkdir()
    try:
        os.link(outside, base / "linked.txt")
    except (OSError, NotImplementedError):
        pytest.skip("hardlinks unavailable")
    with pytest.raises(UnsafePathError):
        write_file_atomic(base, "linked.txt", b"overwrite")
    assert outside.read_bytes() == b"secret"


def test_atomic_write_and_read_refuse_symlinked_directories(tmp_path):
    from src.platform.workspace import read_file_contained, write_file_atomic

    base, outside = tmp_path / "ws", tmp_path / "outside"
    base.mkdir()
    outside.mkdir()
    (outside / "f.txt").write_bytes(b"x")
    _make_dir_link(base / "sub", outside)
    with pytest.raises(UnsafePathError):
        write_file_atomic(base, "sub/new.txt", b"x")
    with pytest.raises(UnsafePathError):
        read_file_contained(base, "sub/f.txt", max_bytes=10)
    assert [p.name for p in outside.iterdir()] == ["f.txt"]
