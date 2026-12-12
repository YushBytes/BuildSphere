"""Opt-in capture of actual Phase 6 API contracts from deterministic local analysis."""

from tests.platform.conftest import client, db, organization, project, user  # noqa: F401
from tests.project_intel.test_workflow_api import _base, analyzed, auth, wired  # noqa: F401

from .conftest import save, skip_unless_capturing

pytestmark = skip_unless_capturing


def test_capture_understanding(client, analyzed, project, user):  # noqa: F811
    version, analysis = analyzed["snapshot_id"], analyzed["analysis_id"]
    base, headers = _base(project), auth(user.id)
    scoped = f"{base}/snapshots/{version}/analyses/{analysis}"
    save("understanding_snapshots", client.get(base + "/snapshots", headers=headers))
    save("understanding_context", client.get(f"{base}/snapshots/{version}/context", headers=headers))
    view = save("understanding", client.get(scoped + "/understanding", headers=headers))
    node = view["topics"][0]["evidence"][0]["symbol_id"]
    save("understanding_semantic", client.get(scoped + "/semantic", params={"focus": node}, headers=headers))
    save("understanding_evidence", client.get(scoped + f"/evidence/{node}", headers=headers))
    check = save(
        "understanding_check",
        client.get(scoped + "/understanding/check", params={"topic_id": "overview"}, headers=headers),
    )
    option = next(item for item in check["options"] if item["label"] == "README.md")
    save(
        "understanding_check_answer",
        client.post(
            scoped + "/understanding/check", json={"topic_id": "overview", "answer": option["id"]}, headers=headers
        ),
    )
    feature = next(topic for topic in view["topics"] if topic["category"] == "feature")
    references = [*view["topics"][0]["evidence"], *(ref for step in feature["steps"] for ref in step["evidence"])]
    ids = {ref["symbol_id"] for ref in references}
    scenes = {}
    proofs = []
    for entity in sorted(ids):
        for include_context in (False, True):
            response = client.get(
                scoped + "/semantic", params={"focus": entity, "include_context": include_context}, headers=headers
            )
            assert response.status_code == 200
            scenes[f"{entity}:{str(include_context).lower()}"] = response.json()
    for entity, line in sorted(
        {(ref["symbol_id"], ref["line"] or 0) for ref in references} | {(value, 0) for value in ids}
    ):
        response = client.get(
            scoped + f"/evidence/{entity}", params={"start_line": line} if line else {}, headers=headers
        )
        proofs.append({"symbol_id": entity, "line": line, "status": response.status_code, "body": response.json()})
    save("understanding_navigation", {"scenes": scenes, "proofs": proofs})
