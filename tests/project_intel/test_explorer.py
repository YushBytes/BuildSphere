# ruff: noqa: F811
"""Immutable source browsing/search: correctness, withholding and tenant boundaries."""

from sqlalchemy import event, select

from src.platform.database import get_session_factory
from src.project_intel.models import SnapshotFile

from .test_workflow_api import analyzed, auth, wired  # noqa: F401


def base(project, analyzed):
    return (
        f"/v1/projects/{project.id}/repository/snapshots/{analyzed['snapshot_id']}"
        f"/analyses/{analyzed['analysis_id']}/code"
    )


def test_directory_source_outline_and_scope(client, analyzed, project, user, other_user):
    url = base(project, analyzed)
    headers = auth(user.id)
    root = client.get(url + "/directory", headers=headers)
    assert root.status_code == 200
    names = root.json()["items"]
    assert names and all("/" not in item["name"] for item in names)
    assert client.get(url + "/directory", params={"prefix": "../"}, headers=headers).status_code == 422
    assert client.get(url + "/directory", headers=auth(other_user.id)).status_code == 404
    assert client.get(url.replace(analyzed["snapshot_id"], "0" * 36) + "/directory", headers=headers).status_code == 404
    with get_session_factory()() as db:
        file = db.scalar(
            select(SnapshotFile).where(
                SnapshotFile.snapshot_id == analyzed["snapshot_id"],
                SnapshotFile.content_status == "stored",
                SnapshotFile.language == "python",
                SnapshotFile.line_count >= 3,
            )
        )
        path = file.path
    response = client.get(url + "/source", params={"path": path, "start": 2, "count": 3}, headers=headers)
    assert response.status_code == 200, response.text
    value = response.json()
    assert value["start_line"] == 2 and len(value["lines"]) <= 3
    assert value["analysis_id"] == analyzed["analysis_id"] and len(value["sha256"]) == 64
    assert response.headers["cache-control"] == "private, no-store"
    assert client.get(url + "/source", params={"path": path, "start": 1000000}, headers=headers).status_code == 422
    assert client.get(url + "/source", params={"path": "../../private"}, headers=headers).status_code == 404
    symbols = client.get(url + "/outline", params={"path": path}, headers=headers)
    assert symbols.status_code == 200 and all(n["path"] == path for n in symbols.json()["items"])


def test_literal_search_paginates_without_losing_matches(client, analyzed, project, user):
    url = base(project, analyzed)
    headers = auth(user.id)
    results = []
    cursor = 0
    for _ in range(20):
        response = client.get(
            url + "/search", params={"mode": "literal", "query": "def ", "limit": 1, "cursor": cursor}, headers=headers
        )
        assert response.status_code == 200, response.text
        data = response.json()
        results.extend(data["items"])
        if data["next_cursor"] is None:
            break
        assert data["next_cursor"] > cursor
        cursor = data["next_cursor"]
    assert len(results) >= 2
    keys = [(item["path"], item["line"]) for item in results]
    assert len(set(keys)) == len(keys)
    assert all("def " in item["excerpt"] for item in results)
    empty = client.get(
        url + "/search", params={"mode": "literal", "query": "unlikely_no_match_82379"}, headers=headers
    ).json()
    assert empty["items"] == []
    symbol = client.get(url + "/search", params={"mode": "symbol", "query": "a", "limit": 2}, headers=headers).json()
    assert len(symbol["items"]) <= 2
    assert client.get(url + "/search", params={"mode": "regex", "query": ".*"}, headers=headers).status_code == 422


def test_literal_scan_uses_batched_inventory_not_per_file_queries(client, analyzed, project):
    from src.project_intel import explorer
    from src.project_intel.models import ProjectAnalysis

    with get_session_factory()() as db:
        analysis = db.get(ProjectAnalysis, analyzed["analysis_id"])
        statements = []
        connection = db.connection()

        def measure(*args):
            statements.append(1)

        event.listen(connection, "before_cursor_execute", measure)
        try:
            result = explorer.search(
                db,
                project,
                analysis,
                query="def",
                mode="literal",
                prefix="",
                category="",
                language="",
                case_sensitive=False,
                cursor=0,
                limit=100,
            )
        finally:
            event.remove(connection, "before_cursor_execute", measure)
        assert result["scanned_files"] > 1 and len(statements) == 1


def test_search_case_and_sensitive_content_boundary(client, analyzed, project, user):
    url = base(project, analyzed)
    headers = auth(user.id)
    insensitive = client.get(url + "/search", params={"query": "readme", "mode": "path"}, headers=headers).json()
    sensitive = client.get(
        url + "/search", params={"query": "readme", "mode": "path", "case_sensitive": True}, headers=headers
    ).json()
    assert any(item["path"] == "README.md" for item in insensitive["items"])
    assert not any(item["path"] == "README.md" for item in sensitive["items"])
    for mode in ["symbol", "literal"]:
        result = client.get(url + "/search", params={"query": "API_KEY", "mode": mode}, headers=headers)
        assert result.status_code == 200 and "AKIAABCDEFGHIJKLMNOP" not in result.text
    withheld = client.get(url + "/source", params={"path": "app/services/orders.py"}, headers=headers)
    assert withheld.status_code == 409 and "AKIAABCDEFGHIJKLMNOP" not in withheld.text
    outline = client.get(url + "/outline", params={"path": "app/services/orders.py"}, headers=headers)
    assert outline.status_code == 409


def test_selected_code_evidence_is_exact_bounded_and_version_scoped(client, analyzed, project):
    import pytest
    from pydantic import ValidationError

    from src.project_intel.models import GraphNode, ProjectAnalysis
    from src.project_intel.source import read_source
    from src.workflows.local_explanation import ExplanationRequest, selected_evidence

    with get_session_factory()() as db:
        analysis = db.get(ProjectAnalysis, analyzed["analysis_id"])
        file = db.scalar(
            select(GraphNode).where(
                GraphNode.analysis_id == analysis.id, GraphNode.kind == "file", GraphNode.path == "app/main.py"
            )
        )
        request = ExplanationRequest(
            version_id=analysis.snapshot_id,
            analysis_id=analysis.id,
            symbol_id=file.node_id,
            question="Explain the selected code.",
            code_kind="selection",
            source_start=2,
            source_end=5,
        )
        evidence = selected_evidence(db, project, analysis, request)
        _, source = read_source(db, project, analysis.snapshot_id, file.path)
        assert evidence[0].lines == source.splitlines()[1:5]
        assert evidence[0].start_line == 2 and evidence[0].end_line == 5
        assert evidence[0].version_id == analysis.snapshot_id
        other = selected_evidence(db, project, analysis, request.model_copy(update={"source_start": 3}))
        assert other[0].id != evidence[0].id
        with pytest.raises(ValidationError):
            ExplanationRequest(**request.model_dump(exclude={"source_end"}), source_end=100)
        with pytest.raises(ValidationError):
            ExplanationRequest(**request.model_dump(exclude={"source_end"}), source_end=1)


def test_long_unicode_and_untrusted_source_remain_bounded(client, wired, project, user):
    from .fixtures import make_zip
    from .test_workflow_api import _run, _upload

    source = "\n".join(
        ["<script>globalThis.sourceExecuted=true</script>", "x" * 5000] + [f"line {i}" for i in range(220)]
    )
    status, run = _run(
        client,
        project,
        user,
        _upload(client, project, user, make_zip({"深い/naïve file.html": source, "empty.txt": ""})),
    )
    assert status == "completed"
    url = base(project, run)
    headers = auth(user.id)
    data = client.get(
        url + "/source", params={"path": "深い/naïve file.html", "start": 1, "count": 3}, headers=headers
    ).json()
    assert len(data["lines"]) == 3 and data["lines"][0].startswith("<script>")
    assert len(data["lines"][1]) == 4096 and data["clipped_lines"] == [2] and not data["complete"]
    later = client.get(
        url + "/source", params={"path": "深い/naïve file.html", "start": 161, "count": 10}, headers=headers
    ).json()
    assert later["start_line"] == 161 and later["lines"] == source.splitlines()[160:170]
    empty = client.get(url + "/source", params={"path": "empty.txt"}, headers=headers).json()
    assert empty["total_lines"] == 0 and empty["lines"] == [] and empty["complete"]
    directory = client.get(url + "/directory", headers=headers).json()
    assert any(item["name"] == "深い" and item["kind"] == "directory" for item in directory["items"])


def test_foreign_and_unknown_source_context_have_the_same_response(client, analyzed, project, other_user):
    url = base(project, analyzed)
    for action, params in [
        ("directory", {}),
        ("source", {"path": "app/main.py"}),
        ("outline", {"path": "app/main.py"}),
        ("search", {"query": "main"}),
    ]:
        denied = client.get(url + "/" + action, params=params, headers=auth(other_user.id))
        absent = client.get(
            url.replace(project.id, "00000000-0000-4000-8000-000000000000") + "/" + action,
            params=params,
            headers=auth(other_user.id),
        )
        assert denied.status_code == absent.status_code == 404
        assert denied.json() == absent.json()


def test_natural_language_discovery_ranks_actual_paths_and_declarations(client, analyzed, project, user):
    url = base(project, analyzed)
    for question in ["Where is authentication implemented?", "Where is get_current_user implemented?"]:
        response = client.get(url + "/search", params={"mode": "discovery", "query": question}, headers=auth(user.id))
        assert response.status_code == 200, response.text
        results = response.json()
        assert any(item["path"] == "app/auth.py" for item in results["items"])
        assert results["terms"] and "not embeddings" in results["semantics"]


def test_exact_entity_rejects_unknown_and_wrong_file_context(client, analyzed, project, user):
    from src.project_intel.models import GraphNode

    with get_session_factory()() as db:
        node = db.scalar(
            select(GraphNode).where(
                GraphNode.analysis_id == analyzed["analysis_id"],
                GraphNode.path == "app/main.py",
                GraphNode.kind == "file",
            )
        )
        identifier = node.node_id
    url = base(project, analyzed) + "/entity"
    headers = auth(user.id)
    result = client.get(url, params={"node": identifier, "path": "app/main.py"}, headers=headers)
    assert result.status_code == 200 and result.json()["node"]["id"] == identifier
    mismatch = client.get(url, params={"node": identifier, "path": "app/auth.py"}, headers=headers)
    absent = client.get(url, params={"node": "f" * 24, "path": "app/auth.py"}, headers=headers)
    assert mismatch.status_code == absent.status_code == 404 and mismatch.json() == absent.json()


def test_literal_search_can_cover_a_single_complete_file(client, analyzed, project, user):
    result = client.get(
        base(project, analyzed) + "/search",
        params={"query": "def ", "mode": "literal", "file": "app/auth.py"},
        headers=auth(user.id),
    )
    assert result.status_code == 200
    assert result.json()["items"] and all(item["path"] == "app/auth.py" for item in result.json()["items"])


def test_saved_explanation_cannot_bypass_later_source_withholding(client, analyzed, project, user):
    import api as api_module
    from src.project_intel.models import GraphNode
    from tests.workflow_support import run_until_settled

    with get_session_factory()() as db:
        node = db.scalar(
            select(GraphNode).where(
                GraphNode.analysis_id == analyzed["analysis_id"],
                GraphNode.kind == "file",
                GraphNode.path == "pyproject.toml",
            )
        )
        identifier = node.node_id
    root = f"/v1/projects/{project.id}/repository"
    headers = auth(user.id)
    created = client.post(
        root + "/explanations",
        headers=headers,
        json={
            "version_id": analyzed["snapshot_id"],
            "analysis_id": analyzed["analysis_id"],
            "symbol_id": identifier,
            "question": "What is the declared project name?",
        },
    )
    assert created.status_code == 202, created.text
    job = created.json()["id"]
    assert run_until_settled(api_module.app.state.boom_registry, job) == "completed"
    assert client.get(root + "/explanations/" + job, headers=headers).json()["result"]
    with get_session_factory()() as db:
        record = db.scalar(
            select(SnapshotFile).where(
                SnapshotFile.snapshot_id == analyzed["snapshot_id"], SnapshotFile.path == "pyproject.toml"
            )
        )
        record.content_status = "secret_excluded"
        db.commit()
    protected = client.get(root + "/explanations/" + job, headers=headers)
    assert protected.status_code == 200 and protected.json()["status"] == "failed"
    assert protected.json()["result"] is None and protected.json()["error_code"] == "SOURCE_UNAVAILABLE"


def test_raw_archive_and_generic_task_views_do_not_bypass_source_protection(client, analyzed, project, user):
    import api as api_module
    from src.boom.engine.models import WorkflowRun
    from src.project_intel.models import GraphNode
    from tests.workflow_support import run_until_settled

    headers = auth(user.id)
    archive_id = analyzed["acquisition"]["archive_artifact_id"]
    archive = client.get(f"/v1/projects/{project.id}/artifacts/{archive_id}/content", headers=headers)
    assert archive.status_code == 409 and archive.json()["code"] == "source_archive_restricted"
    assert "AKIAABCDEFGHIJKLMNOP" not in archive.text
    with get_session_factory()() as db:
        file = db.scalar(
            select(GraphNode).where(
                GraphNode.analysis_id == analyzed["analysis_id"],
                GraphNode.kind == "file",
                GraphNode.path == "pyproject.toml",
            )
        )
        node = file.node_id
    root = f"/v1/projects/{project.id}/repository"
    created = client.post(
        root + "/explanations",
        headers=headers,
        json={
            "version_id": analyzed["snapshot_id"],
            "analysis_id": analyzed["analysis_id"],
            "symbol_id": node,
            "question": "What is the declared project name?",
        },
    )
    assert created.status_code == 202, created.text
    identifier = created.json()["id"]
    assert run_until_settled(api_module.app.state.boom_registry, identifier) == "completed"
    with get_session_factory()() as db:
        run = db.get(WorkflowRun, identifier)
        task = run.tasks[0].id
    generic = client.get(f"/v1/projects/{project.id}/runs/{identifier}/tasks/{task}", headers=headers)
    assert generic.status_code == 200, generic.text
    assert generic.json()["result"] is None
    assert client.get(root + "/explanations/" + identifier, headers=headers).json()["result"]
