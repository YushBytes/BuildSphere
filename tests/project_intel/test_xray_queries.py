# ruff: noqa: F811
"""Controlled stored graphs exercise traversal cost and direction independently of AI."""

from sqlalchemy import event

from src.platform.database import get_session_factory
from src.project_intel import graph
from src.project_intel.models import GraphEdge, GraphNode

from .test_workflow_api import analyzed, auth, wired  # noqa: F401


def test_wide_frontier_is_batched_and_cycle_safe(client, analyzed):
    analysis = analyzed["analysis_id"]
    ids = [graph.node_id("function", f"controlled:{i}") for i in range(301)]
    with get_session_factory()() as db:
        db.add_all(
            GraphNode(analysis_id=analysis, node_id=nid, kind="function", name=f"controlled_{i}", attrs={})
            for i, nid in enumerate(ids)
        )
        db.add_all(
            GraphEdge(
                analysis_id=analysis,
                edge_id=graph.edge_id("CALLS", ids[0], nid),
                kind="CALLS",
                source_id=ids[0],
                target_id=nid,
                evidence={"method": "controlled_test_fixture"},
            )
            for nid in ids[1:]
        )
        db.add(
            GraphEdge(
                analysis_id=analysis,
                edge_id=graph.edge_id("CALLS", ids[1], ids[0]),
                kind="CALLS",
                source_id=ids[1],
                target_id=ids[0],
                evidence={"method": "controlled_test_fixture"},
            )
        )
        db.commit()
        statements = []
        connection = db.connection()

        def measured(*args):
            statements.append(1)

        event.listen(connection, "before_cursor_execute", measured)
        try:
            result = graph.traverse(db, analysis, ids[0], depth=3, edge_kinds=["CALLS"], direction="out", max_nodes=500)
        finally:
            event.remove(connection, "before_cursor_execute", measured)
        assert result is not None and len(result["nodes"]) == 301
        assert len(statements) <= 5
        assert result["truncated"] is False
        assert len(result["edges"]) == 301
        assert all(node["depth"] == (0 if node["id"] == ids[0] else 1) for node in result["nodes"])
        incoming = graph.traverse(db, analysis, ids[0], depth=1, edge_kinds=["CALLS"], direction="in", max_nodes=500)
        assert {node["id"] for node in incoming["nodes"]} == {ids[0], ids[1]}
        bounded = graph.traverse(db, analysis, ids[0], depth=2, edge_kinds=["CALLS"], direction="out", max_nodes=5)
        assert len(bounded["nodes"]) == 5 and "nodes" in bounded["limits_reached"]
        filtered = graph.traverse(db, analysis, ids[0], depth=2, edge_kinds=["IMPORTS"], direction="both", max_nodes=5)
        assert len(filtered["nodes"]) == 1 and filtered["edges"] == []
        path = graph.find_path(
            db, analysis, ids[1], ids[2], depth=3, edge_kinds=["CALLS"], direction="out", max_nodes=500
        )
        assert path["status"] == "found"
        assert [node["id"] for node in path["nodes"]] == [ids[1], ids[0], ids[2]]
        assert all(edge["kind"] == "CALLS" for edge in path["edges"])
        absent = graph.find_path(
            db, analysis, ids[2], ids[1], depth=3, edge_kinds=["CALLS"], direction="out", max_nodes=500
        )
        assert absent["status"] == "no_path_within_depth" and absent["nodes"] == []
        assert (
            graph.find_path(db, analysis, ids[0], "foreign", depth=3, edge_kinds=None, direction="out", max_nodes=500)
            is None
        )


def test_path_api_enforces_project_scope_and_limits(client, analyzed, project, user, other_user):
    with get_session_factory()() as db:
        node = db.query(GraphNode).filter(GraphNode.analysis_id == analyzed["analysis_id"]).first()
        node_id = node.node_id
    url = f"/v1/projects/{project.id}/repository/analyses/{analyzed['analysis_id']}/graph/path"
    params = {"source": node_id, "target": node_id, "depth": 1}
    response = client.get(url, params=params, headers=auth(user.id))
    assert response.status_code == 200
    assert response.json()["status"] == "found"
    assert [item["id"] for item in response.json()["nodes"]] == [node_id]
    assert client.get(url, params=params, headers=auth(other_user.id)).status_code == 403
    assert client.get(url, params={**params, "target": "f" * 24}, headers=auth(user.id)).status_code == 404
    assert client.get(url, params={**params, "depth": 99}, headers=auth(user.id)).status_code == 422
    assert client.get(url, params={**params, "edge_kinds": "INVENTED"}, headers=auth(user.id)).status_code == 422


def test_hierarchy_aggregates_real_inventory_and_inspectable_edges(client, analyzed, project, user, other_user):
    base = (
        f"/v1/projects/{project.id}/repository/snapshots/{analyzed['snapshot_id']}"
        f"/analyses/{analyzed['analysis_id']}/xray"
    )
    response = client.get(base + "/hierarchy", headers=auth(user.id))
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["groups"] and result["scope_files"] == result["loaded_files"]
    assert result["stored_nodes"] > result["loaded_groups"]
    assert all(group["id"].startswith("group:") for group in result["groups"])
    assert response.headers["cache-control"] == "private, no-store"
    for aggregate in result["relationships"]:
        members = client.get(
            base + "/aggregate-members",
            params={"source_key": aggregate["source"], "target_key": aggregate["target"], "kind": aggregate["kind"]},
            headers=auth(user.id),
        )
        assert members.status_code == 200, members.text
        assert members.json()["total"] == aggregate["count"]
        assert all(item["kind"] == aggregate["kind"] for item in members.json()["items"])
    assert client.get(base + "/hierarchy", headers=auth(other_user.id)).status_code == 403
    assert client.get(base + "/hierarchy", params={"prefix": "../"}, headers=auth(user.id)).status_code == 422
    assert client.get(base + "/hierarchy", params={"category": "invented"}, headers=auth(user.id)).status_code == 422


def test_directed_cycle_witnesses_are_real_and_bounded():
    from src.project_intel.xray import cycle_witnesses

    nodes = [{"id": name} for name in ("a", "b", "c", "d")]
    edges = [
        {"id": name, "source": source, "target": target}
        for name, source, target in (("ab", "a", "b"), ("bc", "b", "c"), ("ca", "c", "a"), ("ad", "a", "d"))
    ]
    witnesses = cycle_witnesses(nodes, edges)
    assert len(witnesses) == 1
    assert witnesses[0]["nodes"] == ["a", "b", "c", "a"]
    assert [edge["id"] for edge in witnesses[0]["edges"]] == ["ab", "bc", "ca"]
    assert cycle_witnesses(nodes, edges[:-2]) == []


def test_entity_and_neighborhood_scope(client, analyzed, project, user, other_user):
    base = (
        f"/v1/projects/{project.id}/repository/snapshots/{analyzed['snapshot_id']}"
        f"/analyses/{analyzed['analysis_id']}/xray"
    )
    response = client.get(base + "/entities", params={"limit": 1}, headers=auth(user.id))
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data["nodes"]) == 1 and data["has_more"]
    next_page = client.get(base + "/entities", params={"limit": 1, "offset": 1}, headers=auth(user.id)).json()
    assert next_page["nodes"][0]["id"] != data["nodes"][0]["id"]
    assert client.get(base + "/entities", headers=auth(other_user.id)).status_code == 403
    node = data["nodes"][0]["id"]
    response = client.get(base + "/neighborhood", params={"node": node}, headers=auth(user.id))
    assert response.status_code == 200
    assert response.json()["version_id"] == analyzed["snapshot_id"]
    assert client.get(base + "/neighborhood", params={"node": "foreign"}, headers=auth(user.id)).status_code == 404
    assert (
        client.get(base + "/neighborhood", params={"node": node, "depth": 99}, headers=auth(user.id)).status_code == 422
    )
    assert client.get(base + "/entities", params={"kinds": "invented"}, headers=auth(user.id)).status_code == 422
    foreign = base.replace(analyzed["snapshot_id"], "foreign-version")
    assert client.get(foreign + "/entities", headers=auth(user.id)).status_code == 404


def test_relationship_explanation_rejects_foreign_context_and_prefers_source_site(client, analyzed, project):
    import pytest

    from src.platform.services.errors import NotFoundError
    from src.project_intel.models import ProjectAnalysis
    from src.workflows.local_explanation import ExplanationRequest, selected_evidence

    with get_session_factory()() as db:
        analysis = db.get(ProjectAnalysis, analyzed["analysis_id"])
        edge = next(
            item
            for item in db.query(GraphEdge).filter(GraphEdge.analysis_id == analysis.id).all()
            if item.evidence.get("path") == "app/main.py" and item.evidence.get("line")
        )
        request = ExplanationRequest(
            version_id=analysis.snapshot_id,
            analysis_id=analysis.id,
            symbol_id=edge.source_id,
            relationship_id=edge.edge_id,
            question="Explain this static relationship and its limitations.",
        )
        records = selected_evidence(db, project, analysis, request)
        assert records[0].path == edge.evidence["path"]
        assert records[0].start_line <= edge.evidence["line"] <= records[0].end_line
        assert all(
            record.analysis_id == analysis.id and record.version_id == analysis.snapshot_id for record in records
        )
        with pytest.raises(NotFoundError):
            selected_evidence(db, project, analysis, request.model_copy(update={"relationship_id": "f" * 24}))
        with pytest.raises(NotFoundError):
            selected_evidence(db, project, analysis, request.model_copy(update={"symbol_id": "f" * 24}))


def test_return_question_cites_function_body_not_response_decorator(client, wired, project, user):
    from src.project_intel.explanation import retrieve
    from src.project_intel.models import ProjectAnalysis

    from .fixtures import make_zip
    from .test_workflow_api import _run, _upload

    code = "from fastapi import FastAPI\napp = FastAPI()\n@app.get('/items', response_model=dict)\ndef read_items():\n"
    code += "".join(f"    value_{i} = {i}\n" for i in range(18))
    code += "    return dict(items=value_17)\n"
    status, run = _run(client, project, user, _upload(client, project, user, make_zip({"app.py": code})))
    assert status == "completed"
    with get_session_factory()() as db:
        analysis = db.get(ProjectAnalysis, run["analysis_id"])
        node = db.query(GraphNode).filter_by(analysis_id=analysis.id, kind="function", name="read_items").one()
        records = retrieve(db, project, analysis, node.node_id, "What object does read_items return?")
        assert any("return dict(items=value_17)" in line for line in records[0].lines)
        assert records[0].start_line > node.line_start + 12
        assert "response_model" not in "\n".join(records[0].lines)
