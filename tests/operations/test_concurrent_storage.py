"""
Concurrent writers of the same content-addressed blob (Phase 12 regression). The performance smoke found that two
repository imports of identical content, run by parallel workers, failed on Windows with PermissionError or a
spurious containment error while publishing the same blob. A concurrent identical write must succeed, while a
blob with different content under the same name must still be refused.
"""

import hashlib
import os
import threading

import pytest

from src.platform.workspace import write_content_addressed
from src.security import UnsafePathError


def test_parallel_identical_writes_all_succeed(tmp_path):
    data = os.urandom(256 * 1024)
    sha = hashlib.sha256(data).hexdigest()
    rel = f"blobs/{sha[:2]}/{sha}"
    errors: list[BaseException] = []
    barrier = threading.Barrier(12)

    def writer() -> None:
        barrier.wait()
        try:
            for _ in range(5):
                write_content_addressed(tmp_path, rel, data, sha)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=writer) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert hashlib.sha256((tmp_path / rel).read_bytes()).hexdigest() == sha
    assert not [p for p in (tmp_path / rel).parent.iterdir() if p.name.startswith(".tmp-")]  # no leftovers


def test_containment_is_still_enforced(tmp_path):
    with pytest.raises(UnsafePathError):
        write_content_addressed(tmp_path, "../escape", b"x", hashlib.sha256(b"x").hexdigest())
