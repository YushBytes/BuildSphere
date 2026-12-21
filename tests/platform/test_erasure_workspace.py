from uuid import uuid4

import pytest

from src.platform.erasure_workspace import purge_quarantine, quarantine_workspace
from src.security import UnsafePathError


def test_quarantine_resumes_and_preserves_shared_content_in_sibling(tmp_path):
    org, project, sibling, operation = (uuid4() for _ in range(4))
    parent = tmp_path / "orgs" / str(org) / "projects"
    first = parent / str(project)
    second = parent / str(sibling)
    for folder in (first, second):
        folder.mkdir(parents=True)
        (folder / "blob").write_bytes(b"same contents")
    assert quarantine_workspace(tmp_path, org, project, operation)
    assert not first.exists()
    assert quarantine_workspace(tmp_path, org, project, operation)
    first.mkdir()
    with pytest.raises(UnsafePathError):
        purge_quarantine(tmp_path, org, project, operation)
    first.rmdir()
    purge_quarantine(tmp_path, org, project, operation)
    purge_quarantine(tmp_path, org, project, operation)
    assert (second / "blob").read_bytes() == b"same contents"
    assert set(parent.iterdir()) == {second}
