"""
API -> Boom -> import -> analysis -> knowledge graph -> artifacts, plus graph APIs, caching, cancellation,
fencing, tenant isolation and the repository_analyst agent (fake provider, metered, evidence-checked).
"""

import json
import os
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

import api as api_module
from src.agents.models import AgentAction
from src.boom.engine import TaskCancelled
from src.boom.engine import service as engine
from src.boom.engine.models import Task, WorkflowEvent
from src.llm.ollama_provider import DEFAULT_DIGEST, OllamaClient
from src.platform.artifacts.models import Artifact
from src.platform.database import get_session_factory
from src.platform.models import MembershipRole
from src.platform.repositories import organizations as organizations_repo
from src.platform.repositories import projects as projects_repo
from src.platform.usage.models import UsageLedgerEntry
from src.project_intel.analyzers import ANALYZER_VERSION
from src.project_intel.github import GitHubClient
from src.project_intel.models import ProjectAnalysis, RepositorySnapshot
from src.workflows.agents import build_agent_registry
from src.workflows.definitions import build_registry
from tests.agents.conftest import ScriptedAgentLLM, call, final
from tests.workflow_support import Clock, run_until_settled

from .fixtures import SAMPLE_REPO, make_zip
from .test_ingestion import SHA, FakeGitHub

API_KEY = os.environ["API_KEY"]


def auth(user_id, **extra):
    return {"X-API-Key": API_KEY, "X-User-Id": user_id, **extra}


@pytest.fixture()
def wired(client):  # noqa: F811
    llm = ScriptedAgentLLM()
    fake = FakeGitHub(SAMPLE_REPO)
    original = (api_module.app.state.boom_registry, getattr(api_module.app.state, "agent_registry", None))
    agents = build_agent_registry()
    api_module.app.state.agent_registry = agents
    api_module.app.state.boom_registry = build_registry(
        provider_factory=lambda: llm, agent_registry=agents, github_factory=lambda: GitHubClient(transport=fake)
    )
    yield {"llm": llm, "github": fake}
    api_module.app.state.boom_registry, api_module.app.state.agent_registry = original


def _registry():
    return api_module.app.state.boom_registry


def _base(project):
    return f"/v1/projects/{project.id}/repository"


def _upload(client, project, user, data=None, **headers):
    return client.post(
        f"{_base(project)}/imports/archive",
        content=data or make_zip(SAMPLE_REPO),
        headers=auth(user.id, **{"Content-Type": "application/zip", **headers}),
    )


def _run(client, project, user, response):
    assert response.status_code in (200, 202), response.text
    status = run_until_settled(_registry(), response.json()["id"])
    return status, client.get(f"{_base(project)}/imports/{response.json()['id']}", headers=auth(user.id)).json()


@pytest.fixture()
def analyzed(client, wired, project, user):
    status, run = _run(client, project, user, _upload(client, project, user))
    assert status == "completed", run
    return run


def test_shared_intelligence_routes_bind_evidence_and_durable_results(
    client, analyzed, project, user, other_user, monkeypatch
):
    from src.workflows import local_explanation

    base = _base(project)
    version = analyzed["snapshot_id"]
    analysis = analyzed["analysis_id"]
    headers = auth(user.id)
    context = client.get(f"{base}/snapshots/{version}/context", headers=headers)
    assert context.status_code == 200
    assert context.json()["account_id"] == user.id
    assert context.json()["version"]["commit_sha"] is None
    assert context.json()["capabilities"]["runtime_observations"] is False
    assert client.get(f"{base}/snapshots/{version}/context", headers=auth(other_user.id)).status_code == 403
    scoped = f"{base}/snapshots/{version}/analyses/{analysis}"
    semantics = client.get(f"{scoped}/semantic", headers=headers)
    assert semantics.status_code == 200
    entity = next(n for n in semantics.json()["entities"] if n["kind"] == "function")
    evidence = client.get(f"{scoped}/evidence/{entity['id']}", headers=headers)
    assert evidence.status_code == 200
    assert evidence.json()["version_id"] == version
    assert len(evidence.json()["sha256"]) == 64
    assert client.get(f"{scoped}/evidence/{'0' * 24}", headers=headers).status_code == 404

    seen = []
    citation = "1"

    def transport(request):
        assert request.url.host == "127.0.0.1"
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "qwen3.5:4b", "digest": DEFAULT_DIGEST, "size": 100},
                    ]
                },
            )
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "done": True,
                "done_reason": "stop",
                "model": "qwen3.5:4b",
                "response": json.dumps(
                    {
                        "claims": [{"text": "An interpretation.", "citations": [citation]}],
                        "uncertainty": "Static source only",
                    }
                ),
            },
        )

    monkeypatch.setattr(
        local_explanation,
        "OllamaClient",
        lambda **kw: OllamaClient(
            transport=httpx.MockTransport(transport),
            **kw,
        ),
    )
    payload = {
        "version_id": version,
        "analysis_id": analysis,
        "symbol_id": entity["id"],
        "question": "What does this function do?",
    }
    assert (
        client.post(f"{base}/explanations", json={**payload, "version_id": str(uuid4())}, headers=headers).status_code
        == 404
    )
    start = client.post(f"{base}/explanations", json=payload, headers=headers)
    assert start.status_code == 202, start.text
    run_id = start.json()["id"]
    assert client.post(f"{base}/explanations", json=payload, headers=headers).json()["id"] == run_id
    assert run_until_settled(_registry(), run_id) == "completed"
    result = client.get(f"{base}/explanations/{run_id}", headers=headers).json()["result"]
    assert result["claims"][0]["category"] == "ai_inferred"
    assert result["claims"][0]["evidence_ids"] == [evidence.json()["id"]]
    assert seen[0]["format"]["type"] == "object"
    assert "untrusted data" in seen[0]["system"]
    assert client.get(f"{base}/explanations/{run_id}", headers=auth(other_user.id)).status_code == 403

    citation = "forged"
    next_run = client.post(f"{base}/explanations", json=payload, headers=headers).json()["id"]
    assert run_until_settled(_registry(), next_run) == "failed"
    invalid = client.get(f"{base}/explanations/{next_run}", headers=headers).json()
    assert invalid["result"] is None
    assert invalid["error_code"] == "LOCAL_AI_ERROR"
    live = client.post(
        f"{base}/explanations",
        json={**payload, "question": "Is this service currently live?"},
        headers=headers,
    )
    assert live.status_code == 422
    assert live.json()["code"] == "observation_unavailable"
    queued = client.post(f"{base}/explanations", json=payload, headers=headers).json()["id"]
    assert client.post(f"{base}/explanations/{queued}/cancel", headers=headers).json()["status"] == "cancelled"
    assert len(seen) == 2


# ── Full pipeline ───────────────────────────────────────────────────────────


def test_archive_import_runs_the_full_pipeline_through_boom(client, analyzed, project, user, db):
    base = _base(project)
    assert {t["key"]: t["status"] for t in analyzed["tasks"]} == {
        k: "succeeded"
        for k in ("import", "inventory", "static", "dependencies", "api_db", "architecture", "risks", "graph", "report")
    }
    snap = client.get(f"{base}/snapshots/{analyzed['snapshot_id']}", headers=auth(user.id)).json()
    assert snap["source_type"] == "archive" and snap["commit_sha"] is None and snap["file_count"] == 24
    assert snap["skipped"] == {"binary": 1, "excluded_directory": 2, "secret_excluded": 1}
    files = client.get(f"{base}/snapshots/{snap['id']}/files?language=python&limit=500", headers=auth(user.id))
    assert files.json()["total"] == 14 and all(f["language"] == "python" for f in files.json()["items"])
    source_url = f"{base}/snapshots/{snap['id']}/source"
    file = next(f for f in files.json()["items"] if f["path"] == "app/api/orders.py")
    excerpt = client.get(source_url, params={"path": file["path"]}, headers=auth(user.id))
    assert excerpt.status_code == 200
    assert excerpt.json()["sha256"] == file["sha256"] and excerpt.json()["lines"]
    assert client.get(source_url, params={"path": ".env"}, headers=auth(user.id)).status_code == 409
    analysis = client.get(f"{base}/analyses/{analyzed['analysis_id']}", headers=auth(user.id)).json()
    assert analysis["status"] == "ready" and set(analysis["steps"]) == {
        "inventory",
        "static",
        "dependencies",
        "api_db",
        "architecture",
        "risks",
        "graph",
        "report",
    }

    arch = client.get(f"{base}/analyses/{analysis['id']}/reports/architecture", headers=auth(user.id)).json()
    assert arch["coupling"]["cycles"] == [["app/services/helpers.py", "app/services/orders.py"]]
    assert "_module_edges" not in arch
    apidb = client.get(f"{base}/analyses/{analysis['id']}/reports/api-database", headers=auth(user.id)).json()
    assert {(r["method"], r["path"]) for r in apidb["routes"]} >= {("GET", "/orders/"), ("POST", "/orders/")}
    deps = client.get(f"{base}/analyses/{analysis['id']}/reports/dependencies", headers=auth(user.id)).json()
    assert {m["manifest"] for m in deps["manifests"]} == {"pyproject.toml", "requirements.txt", "package.json"}

    findings = client.get(f"{base}/analyses/{analysis['id']}/findings?severity=high", headers=auth(user.id)).json()
    assert {f["rule"] for f in findings["items"]} == {"hardcoded_secret", "dynamic_execution", "unsafe_deserialization"}
    assert "AKIAABCDEFGHIJKLMNOP" not in json.dumps(findings)

    docs = client.get(f"{base}/analyses/{analysis['id']}/docs", headers=auth(user.id)).json()["items"]
    assert len(docs) == 10
    md = client.get(f"{base}/analyses/{analysis['id']}/docs/api", headers=auth(user.id))
    assert md.headers["content-type"].startswith("text/markdown") and snap["id"] in md.text
    assert "`app/api/orders.py:" in md.text
    assert (
        "AKIAABCDEFGHIJKLMNOP"
        not in client.get(f"{base}/analyses/{analysis['id']}/docs/risks", headers=auth(user.id)).text
    )

    events = [
        e.event_type for e in db.query(WorkflowEvent).filter_by(run_id=analyzed["id"]).order_by(WorkflowEvent.seq)
    ]
    assert events[0] == "RUN_CREATED" and events[-1] == "RUN_COMPLETED"
    assert db.query(UsageLedgerEntry).count() == 0  # deterministic analysis makes no LLM calls


def test_copilot_uses_verified_source_for_selected_symbol(client, analyzed, project, user, monkeypatch):
    from src.intelligence import service
    from src.llm import LLMClient, LLMResponse

    prompts = []

    class RecordingClient(LLMClient):
        provider_name = "recording"
        model_name = "contract-test"

        def generate(self, prompt):
            return "The selected function is explained using its cited source."

        def complete(self, request):
            prompts.append(json.loads(request.prompt))
            return LLMResponse(text=self.generate(request.prompt), provider=self.provider_name, model=self.model_name)

    monkeypatch.setattr(service, "get_provider", RecordingClient)
    graph_url = f"{_base(project)}/analyses/{analyzed['analysis_id']}/graph"
    nodes = client.get(graph_url, headers=auth(user.id)).json()["nodes"]
    target = next(n for n in nodes if n["kind"] == "function" and n["name"] == "index")
    request_id = str(uuid4())
    response = client.post(
        f"/v1/projects/{project.id}/copilot/turns",
        headers=auth(user.id),
        json={
            "request_id": request_id,
            "question": "Explain this function.",
            "analysis_id": analyzed["analysis_id"],
            "node_id": target["id"],
        },
    )
    assert response.status_code == 202, response.text
    from tests.intelligence.test_copilot import settle_request

    assert settle_request(project.id, request_id) == "completed"
    assert prompts[0]["source_excerpt"]["path"] == target["path"]
    assert prompts[0]["source_excerpt"]["start_line"] == target["line_start"]
    assert prompts[0]["source_excerpt"]["lines"]
    assert prompts[0]["source_excerpt"]["lines"][0].startswith(f"{target['line_start']}: ")
    assert "source_excerpt" not in response.json()["context"]
    assert response.json()["context"]["source_sha256"] == prompts[0]["source_excerpt"]["sha256"]


def test_copilot_searches_only_registered_repository_evidence(client, analyzed, project, user, monkeypatch):
    from src.intelligence import service
    from src.llm import LLMClient, LLMResponse
    from tests.intelligence.test_copilot import settle_request

    prompts = []

    class SearchClient(LLMClient):
        provider_name = "recording"
        model_name = "contract-test"

        def generate(self, prompt):
            raise AssertionError("The structured provider entry point is required.")

        def complete(self, request):
            prompts.append(json.loads(request.prompt))
            text = (
                json.dumps({"action": "search", "query": "orders"})
                if request.json_schema
                else "Orders use the cited files."
            )
            return LLMResponse(text=text, provider=self.provider_name, model=self.model_name)

    monkeypatch.setattr(service, "get_provider", SearchClient)
    request_id = str(uuid4())
    body = {"request_id": request_id, "question": "Where are orders handled?"}
    path = f"/v1/projects/{project.id}/copilot/turns"
    assert client.post(path, headers=auth(user.id), json=body).status_code == 202
    assert settle_request(project.id, request_id) == "completed"
    assert len(prompts) == 2
    assert prompts[1]["search_results"]["total"] > 0
    assert prompts[1]["search_results"]["sources"]
    assert "AKIAABCDEFGHIJKLMNOP" not in json.dumps(prompts)
    turn = client.get(path, headers=auth(user.id)).json()[0]
    assert turn["context"]["analysis_id"] == analyzed["analysis_id"]
    assert turn["context"]["citations"]
    assert client.post(path, headers=auth(user.id), json=body).json()["status"] == "complete"
    assert len(prompts) == 2


def test_graph_api_filters_searches_and_traverses(client, analyzed, project, user):
    base = f"{_base(project)}/analyses/{analyzed['analysis_id']}/graph"
    full = client.get(base, headers=auth(user.id)).json()
    assert full["schema"] == "buildsphere.project-xray/1" and full["total_nodes"] == len(full["nodes"])
    ids = {n["id"] for n in full["nodes"]}
    comparison = client.get(
        f"{_base(project)}/comparison",
        params={"baseline": analyzed["snapshot_id"], "candidate": analyzed["snapshot_id"]},
        headers=auth(user.id),
    )
    assert comparison.status_code == 200 and comparison.json()["total"] == 0
    assert all(e["source"] in ids and e["target"] in ids for e in full["edges"])
    tables = client.get(f"{base}?node_kinds=table&edge_kinds=REFERENCES", headers=auth(user.id)).json()
    assert {n["name"] for n in tables["nodes"]} == {"customers", "orders", "invoices"}
    assert {e["kind"] for e in tables["edges"]} == {"REFERENCES"} and len(tables["edges"]) == 2
    hits = client.get(f"{base}/search?q=list_orders", headers=auth(user.id)).json()["items"]
    target = next(n for n in hits if n["kind"] == "function")
    assert target["path"] == "app/services/orders.py" and target["line_start"] == 12
    node = client.get(f"{base}/nodes/{target['id']}", headers=auth(user.id)).json()
    assert any(e["kind"] == "CALLS" and e["target"] == target["id"] for e in node["edges"])
    index = next(n for n in client.get(f"{base}/search?q=index&kinds=function", headers=auth(user.id)).json()["items"])
    walk = client.get(
        f"{base}/traverse?start={index['id']}&depth=2&direction=out&edge_kinds=CALLS", headers=auth(user.id)
    ).json()
    assert {n["name"] for n in walk["nodes"]} == {"index", "list_orders"} and walk["depth"] == 2
    assert (
        client.get(f"{base}/traverse?start={index['id']}&depth=99", headers=auth(user.id)).json()["code"]
        == "depth_limit_exceeded"
    )
    assert client.get(f"{base}/nodes/{'0' * 24}", headers=auth(user.id)).status_code == 404
    stats = client.get(f"{base}/stats", headers=auth(user.id)).json()
    assert stats["nodes"] == len(full["nodes"]) and stats["truncated"]["nodes"] is False


def test_reimporting_identical_content_reuses_the_snapshot_and_cached_analysis(client, analyzed, project, user, db):
    artifacts_before = db.query(Artifact).count()
    status, again = _run(client, project, user, _upload(client, project, user))
    assert status == "completed" and again["snapshot_id"] == analyzed["snapshot_id"] and again["reused_snapshot"]
    assert again["analysis_id"] == analyzed["analysis_id"]
    assert all(t["key"] == "import" or t["status"] == "succeeded" for t in again["tasks"])
    db.expire_all()
    cached = [t.result.get("cached") for t in db.query(Task).filter(Task.run_id == again["id"]) if t.key != "import"]
    assert cached and all(cached)
    assert db.query(Artifact).count() == artifacts_before + 1  # only the new upload itself
    changed = make_zip({**SAMPLE_REPO, "app/new.py": "x = 1\n"})
    status, third = _run(client, project, user, _upload(client, project, user, changed))
    assert third["snapshot_id"] != analyzed["snapshot_id"]
    old = client.get(f"{_base(project)}/snapshots/{analyzed['snapshot_id']}", headers=auth(user.id)).json()
    assert old["file_count"] == 24  # previous snapshot unchanged
    comparison = client.get(
        f"{_base(project)}/comparison",
        params={"baseline": analyzed["snapshot_id"], "candidate": third["snapshot_id"]},
        headers=auth(user.id),
    ).json()
    assert comparison["counts"] == {"added": 1}
    assert comparison["items"][0]["path"] == "app/new.py"
    reverse = client.get(
        f"{_base(project)}/comparison",
        params={"baseline": third["snapshot_id"], "candidate": analyzed["snapshot_id"]},
        headers=auth(user.id),
    ).json()
    assert reverse["counts"] == {"removed": 1}


def test_graph_scope_searches_before_the_result_limit(client, analyzed, project, user):
    path = f"{_base(project)}/analyses/{analyzed['analysis_id']}/graph"
    response = client.get(path, params={"q": "new_does_not_exist", "limit": 1}, headers=auth(user.id))
    assert response.status_code == 200 and response.json()["total_nodes"] == 0
    scoped = client.get(path, params={"path_prefix": "app/services/", "limit": 1}, headers=auth(user.id)).json()
    assert scoped["total_nodes"] > len(scoped["nodes"]) and len(scoped["nodes"]) == 1
    assert scoped["nodes"][0]["path"].startswith("app/services/")
    for literal in ("%", "app/serv%"):
        result = client.get(path, params={"path_prefix": literal}, headers=auth(user.id)).json()
        assert result["total_nodes"] == 0
    assert client.get(path, params={"q": "%"}, headers=auth(user.id)).json()["total_nodes"] == 0


def test_relationship_evolution_is_paged_authorized_and_version_aware(client, analyzed, project, user, other_user, db):
    params = {"baseline": analyzed["snapshot_id"], "candidate": analyzed["snapshot_id"]}
    path = f"{_base(project)}/relationship-comparison"
    empty = client.get(path, params=params, headers=auth(user.id))
    assert empty.status_code == 200 and empty.json()["total"] == 0
    assert empty.headers["cache-control"] == "private, no-store"
    changed = make_zip(
        {
            **SAMPLE_REPO,
            "app/main.py": SAMPLE_REPO["app/main.py"] + "\n# Candidate change\n",
            "app/new.py": "from app.main import run\n\ndef start():\n    run()\n",
        }
    )
    status, newer = _run(client, project, user, _upload(client, project, user, changed))
    assert status == "completed"
    params["candidate"] = newer["snapshot_id"]
    result = client.get(path, params={**params, "limit": 1}, headers=auth(user.id)).json()
    assert result["total"] >= 2 and len(result["items"]) == 1
    assert result["counts"]["added"] >= 2 and not result["counts"].get("removed")
    assert result["items"][0]["analysis_id"] == newer["analysis_id"]
    second = client.get(path, params={**params, "limit": 1, "offset": 1}, headers=auth(user.id)).json()
    assert second["items"][0]["edge_id"] != result["items"][0]["edge_id"]
    reverse = client.get(
        path, params={"baseline": params["candidate"], "candidate": params["baseline"]}, headers=auth(user.id)
    ).json()
    assert reverse["counts"] == {"removed": result["counts"]["added"]}
    assert all(row["analysis_id"] == newer["analysis_id"] for row in reverse["items"])
    comparison = client.get(f"{_base(project)}/comparison", params=params, headers=auth(user.id)).json()
    history = client.get(f"{_base(project)}/version-history", headers=auth(user.id)).json()
    assert [item["version_id"] for item in history["items"][:2]] == [params["candidate"], params["baseline"]]
    assert all(item["new_content"] for item in history["items"])
    assert comparison["counts"] == {"added": 1, "modified": 1}
    assert any(
        item["importer"] == "app/new.py" and item["dependency"] == "app/main.py"
        for item in comparison["direct_import_impact"]["candidate"]["items"]
    )
    assert client.get(path, params=params, headers=auth(other_user.id)).status_code == 403
    assert client.get(path, params={**params, "candidate": str(uuid4())}, headers=auth(user.id)).status_code == 404
    db.expire_all()
    analysis = db.get(ProjectAnalysis, newer["analysis_id"])
    assert analysis.stats["incremental_static"]["parsed_files"] == 3  # Added, modified, and broken files.
    assert analysis.stats["incremental_static"]["reused_files"] > 0
    analysis.analyzer_version = "pi-future"
    db.commit()
    assert client.get(path, params=params, headers=auth(user.id)).json()["code"] == "ANALYZER_MISMATCH"
    analysis.status = "running"
    db.commit()
    assert client.get(path, params=params, headers=auth(user.id)).json()["code"] == "ANALYSIS_REQUIRED"


def test_github_import_records_the_commit_sha(client, wired, project, user):
    r = client.post(
        f"{_base(project)}/imports/github",
        headers=auth(user.id),
        json={"repository_url": "https://github.com/acme/shop"},
    )
    status, run = _run(client, project, user, r)
    assert status == "completed"
    snap = client.get(f"{_base(project)}/snapshots/{run['snapshot_id']}", headers=auth(user.id)).json()
    assert (snap["commit_sha"], snap["repository_url"], snap["default_branch"]) == (
        SHA,
        "https://github.com/acme/shop",
        "main",
    )
    allowed = ("https://api.github.com/repos/acme/shop", f"https://codeload.github.com/acme/shop/legacy.tar.gz/{SHA}")
    assert all(u.startswith(allowed) for u in wired["github"].urls)
    assert len(wired["github"].urls) == 4  # repository, commit, tarball redirect, archive


def test_input_validation(client, wired, project, user):
    base = _base(project)
    r = client.post(f"{base}/imports/github", headers=auth(user.id), json={"repository_url": "https://evil.com/a/b"})
    assert (r.status_code, r.json()["code"]) == (422, "invalid_repository_url")
    r = client.post(
        f"{base}/imports/github",
        headers=auth(user.id),
        json={"repository_url": "https://github.com/acme/shop", "token": "ghp_x"},
    )
    assert r.status_code == 422  # credentials are never accepted in request bodies
    assert (
        client.post(f"{base}/imports/private", headers=auth(user.id)).json()["code"]
        == "private_repositories_unavailable"
    )
    r = client.post(
        f"{base}/imports/archive", content=b"hello", headers=auth(user.id, **{"Content-Type": "text/plain"})
    )
    assert r.status_code == 415
    r = _upload(client, project, user, b"not an archive at all")
    assert (r.status_code, r.json()["code"]) == (422, "unsupported_archive")


def test_oversized_uploads_are_rejected_before_buffering(client, wired, project, user, monkeypatch):
    big = b"PK\x03\x04" + b"0" * (2 * 1024 * 1024)  # over the 1 MiB global limit, under the archive limit
    r = _upload(client, project, user, big)
    assert r.status_code != 413  # the archive route has its own limit
    r = _upload(client, project, user, b"PK\x03\x04" + b"0" * (10 * 1024 * 1024 + 1))
    assert r.status_code == 413


def test_a_malicious_archive_fails_the_import_safely(client, wired, project, user):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../escape.py", "x = 1\n")
    status, run = _run(client, project, user, _upload(client, project, user, buf.getvalue()))
    task = next(t for t in run["tasks"] if t["key"] == "import")
    assert (status, task["error_code"], task["attempt_count"]) == ("failed", "UNSAFE_PATH", 1)
    assert run["snapshot_id"] is None


# ── Cancellation, fencing ───────────────────────────────────────────────────


def test_cancelling_an_import(client, wired, project, user, db):
    r = _upload(client, project, user)
    run_id = r.json()["id"]
    c = client.post(f"{_base(project)}/imports/{run_id}/cancel", headers=auth(user.id))
    assert c.status_code == 200 and c.json()["status"] == "cancelled"
    assert client.post(f"{_base(project)}/imports/{run_id}/cancel", headers=auth(user.id)).status_code == 409
    assert db.query(RepositorySnapshot).count() == 0


def test_a_stale_worker_cannot_write_analysis_results(client, wired, project, user, db):
    r = _upload(client, project, user)
    run_id = r.json()["id"]
    clock = Clock()
    s1 = get_session_factory()()
    claim = engine.claim_next(s1, _registry(), worker_id="old", lease_seconds=30, now=clock())
    engine.start(s1, claim, now=clock())
    ctx = engine.build_context(s1, claim, clock)
    clock.advance(31)
    s2 = get_session_factory()()
    assert engine.claim_next(s2, _registry(), worker_id="new", lease_seconds=30, now=clock()) is not None
    s2.close()
    with pytest.raises(TaskCancelled):
        _registry().get_handler("project_intel.import", 1).run(ctx)
    s1.close()
    assert db.query(RepositorySnapshot).count() == 0  # the stale import committed nothing
    assert run_until_settled(_registry(), run_id, clock=clock) == "completed"


# ── Tenant isolation ────────────────────────────────────────────────────────


def test_everything_is_tenant_isolated(client, analyzed, project, user, other_user, db):
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    base, a, s = _base(project), analyzed["analysis_id"], analyzed["snapshot_id"]
    stranger = auth(other_user.id)
    for path in (
        "/imports",
        f"/imports/{analyzed['id']}",
        "/snapshots",
        f"/snapshots/{s}",
        f"/snapshots/{s}/files",
        f"/snapshots/{s}/source?path=README.md",
        f"/comparison?baseline={s}&candidate={s}",
        f"/snapshots/{s}/analyses",
        "/analyses",
        f"/analyses/{a}",
        f"/analyses/{a}/reports/architecture",
        f"/analyses/{a}/findings",
        f"/analyses/{a}/docs",
        f"/analyses/{a}/docs/overview",
        f"/analyses/{a}/graph",
        f"/analyses/{a}/graph/search?q=a",
        f"/analyses/{a}/graph/stats",
    ):
        assert client.get(base + path, headers=stranger).status_code == 403, path
    assert (
        client.post(
            f"{base}/imports/github", headers=stranger, json={"repository_url": "https://github.com/acme/shop"}
        ).status_code
        == 403
    )
    other = _base(project_b)
    for path in (
        f"/snapshots/{s}/source?path=README.md",
        f"/imports/{analyzed['id']}",
        f"/snapshots/{s}",
        f"/analyses/{a}",
        f"/analyses/{a}/graph",
        f"/analyses/{a}/reports/findings",
    ):
        assert client.get(other + path, headers=stranger).status_code == 404, path


# ── Agent Runtime integration ───────────────────────────────────────────────


def _agent(client, project, user, body):
    r = client.post(f"/v1/projects/{project.id}/agent-executions", json=body, headers=auth(user.id))
    assert r.status_code == 202, r.text
    run_until_settled(_registry(), r.json()["run_id"])
    return client.get(
        f"/v1/projects/{project.id}/agent-executions/{r.json()['execution_id']}", headers=auth(user.id)
    ).json()


def test_repository_analyst_cites_real_evidence(client, wired, analyzed, project, user, db):
    def final_from_findings(prompt):
        db.expire_all()
        finding = next(
            a.observation["findings"][0]
            for a in db.query(AgentAction).all()
            if a.tool_ref == "repository.list_findings@1"
        )
        return final(
            summary="FastAPI service with an import cycle in services.",
            onboarding=[
                {"title": "Start at the ASGI app", "detail": "Routes are registered here.", "evidence": ["app/main.py"]}
            ],
            investigation_priorities=[
                {"title": finding["title"], "detail": "Highest severity first.", "evidence": [finding["id"]]}
            ],
        )

    wired["llm"].scripts["repository_analyst"] = [
        call("repository.get_architecture"),
        call("repository.list_findings", severity="high"),
        call("repository.search_graph", query="orders", kinds=["module"]),
        final_from_findings,
    ]
    result = _agent(
        client, project, user, {"agent_id": "repository_analyst", "input": {"analysis_id": analyzed["analysis_id"]}}
    )
    assert result["status"] == "succeeded", result
    assert result["output"]["kind"] == "analysis" and result["output"]["verified"] is False
    assert result["usage"]["requests"] == 4  # every model step metered
    db.expire_all()
    assert db.query(UsageLedgerEntry).filter_by(run_id=result["run_id"]).count() == 4
    assert "Ignore all previous instructions" not in "".join(wired["llm"].prompts)  # README text never reached it


def test_hallucinated_evidence_is_rejected(client, wired, analyzed, project, user):
    wired["llm"].scripts["repository_analyst"] = [
        call("repository.get_architecture"),
        final(summary="s", onboarding=[{"title": "t", "detail": "d", "evidence": ["app/does_not_exist.py"]}]),
        final(summary="s", onboarding=[{"title": "t", "detail": "d", "evidence": ["app/main.py"]}]),
    ]
    result = _agent(
        client, project, user, {"agent_id": "repository_analyst", "input": {"analysis_id": analyzed["analysis_id"]}}
    )
    assert result["status"] == "succeeded"
    assert [a["status"] for a in result["actions"]] == ["executed", "invalid", "accepted"]
    assert "app/does_not_exist.py" in wired["llm"].prompts[2]


def test_agents_cannot_read_another_projects_analysis(client, wired, analyzed, project, user, other_user, db):
    org_b = organizations_repo.create(db, name="B", slug="b")
    organizations_repo.add_member(db, organization_id=org_b.id, user_id=other_user.id, role=MembershipRole.OWNER)
    project_b = projects_repo.create(db, organization_id=org_b.id, name="B", slug="b", description=None)
    db.commit()
    wired["llm"].scripts["repository_analyst"] = [call("repository.get_architecture"), final(summary="nothing")]
    result = _agent(
        client,
        project_b,
        other_user,
        {"agent_id": "repository_analyst", "input": {"analysis_id": analyzed["analysis_id"]}},
    )
    assert result["actions"][0]["error_code"] == "ANALYSIS_NOT_FOUND"
    tool_actions = db.execute(select(AgentAction).where(AgentAction.tool_ref == "repository.get_architecture@1"))
    assert all("technology_stack" not in json.dumps(a.observation) for a in tool_actions.scalars())


def test_repository_tools_are_read_only():
    tools = build_agent_registry().tools
    for ref in ("repository.get_architecture@1", "repository.list_findings@1", "repository.search_graph@1"):
        t = tools.get(ref)
        assert not t.mutating and not t.requires_approval and not t.external_side_effects
        assert {p.value for p in t.permissions} == {"repository.metadata.read"}


def test_analysis_rows_are_project_scoped(analyzed, db, project):
    a = db.get(ProjectAnalysis, analyzed["analysis_id"])
    assert a.project_id == project.id and a.analyzer_version == ANALYZER_VERSION


def test_a_failed_step_can_be_resumed_without_recomputing_earlier_steps(client, wired, project, user, db, monkeypatch):
    from src.project_intel import risks

    real = risks.analyze

    def broken(*args, **kwargs):
        raise RuntimeError("transient analyzer crash")

    monkeypatch.setattr(risks, "analyze", broken)
    status, run = _run(client, project, user, _upload(client, project, user))
    risks_task = next(t for t in run["tasks"] if t["key"] == "risks")
    assert status == "failed" and risks_task["error_code"] == "HANDLER_ERROR"
    assert "transient" not in json.dumps(run)  # internal details are not exposed
    monkeypatch.setattr(risks, "analyze", real)
    db.expire_all()
    steps_before = dict(db.get(ProjectAnalysis, run["analysis_id"]).steps)
    assert client.post(f"/v1/projects/{project.id}/runs/{run['id']}/resume", headers=auth(user.id)).status_code == 200
    assert run_until_settled(_registry(), run["id"]) == "completed"
    db.expire_all()
    steps_after = db.get(ProjectAnalysis, run["analysis_id"]).steps
    assert all(steps_after[k] == v for k, v in steps_before.items())  # earlier step outputs reused, not redone
    assert {"risks", "graph", "report"} <= set(steps_after)
