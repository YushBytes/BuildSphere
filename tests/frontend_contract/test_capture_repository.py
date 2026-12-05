"""Captures Project Intelligence (imports, snapshots, analyses, X-Ray graph) responses for the frontend (opt-in)."""

from tests.platform.conftest import client, db, organization, project, user  # noqa: F401
from tests.project_intel.test_workflow_api import _base, _run, _upload, analyzed, auth, wired  # noqa: F401

from .conftest import save, skip_unless_capturing

pytestmark = skip_unless_capturing


def test_capture_repository(client, analyzed, project, user):  # noqa: F811
    h, b = auth(user.id), _base(project)
    save("repo_import", analyzed)
    save("repo_imports", client.get(f"{b}/imports", headers=h))
    save("repo_snapshots", client.get(f"{b}/snapshots", headers=h))
    snap = save("repo_snapshot", client.get(f"{b}/snapshots/{analyzed['snapshot_id']}", headers=h))
    save("repo_snapshot_files", client.get(f"{b}/snapshots/{snap['id']}/files?limit=50", headers=h))
    save("repo_analyses", client.get(f"{b}/analyses", headers=h))
    aid = analyzed["analysis_id"]
    save("repo_analysis", client.get(f"{b}/analyses/{aid}", headers=h))
    for kind in (
        "inventory",
        "dependencies",
        "api-database",
        "architecture",
        "findings",
        "graph-summary",
        "docs-index",
    ):
        r = client.get(f"{b}/analyses/{aid}/reports/{kind}", headers=h)
        if r.status_code == 200:
            save(f"repo_report_{kind}", r)
    save("repo_findings", client.get(f"{b}/analyses/{aid}/findings", headers=h))
    docs = save("repo_docs", client.get(f"{b}/analyses/{aid}/docs", headers=h))
    items = docs.get("items", docs) if isinstance(docs, dict) else docs
    if items:
        name = items[0]["name"] if isinstance(items[0], dict) else items[0]
        r = client.get(f"{b}/analyses/{aid}/docs/{name}", headers=h)
        save(
            "repo_doc",
            r.json()
            if r.headers.get("content-type", "").startswith("application/json")
            else {"name": name, "content": r.text},
        )
    graph = save("graph", client.get(f"{b}/analyses/{aid}/graph?limit=500", headers=h))
    save("graph_stats", client.get(f"{b}/analyses/{aid}/graph/stats", headers=h))
    save("graph_search", client.get(f"{b}/analyses/{aid}/graph/search?q=orders", headers=h))
    nodes = graph.get("nodes", [])
    if nodes:
        nid = nodes[0]["id"]
        save("graph_node", client.get(f"{b}/analyses/{aid}/graph/nodes/{nid}", headers=h))
        save(
            "graph_traverse",
            client.get(f"{b}/analyses/{aid}/graph/traverse?start={nid}&depth=2&direction=both", headers=h),
        )
