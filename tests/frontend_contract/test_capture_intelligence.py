"""Captures platform, Intelligence and Boom run responses for the frontend (opt-in)."""

from tests.intelligence.test_api import _brief, _put_idea, auth, base, scripted  # noqa: F401
from tests.platform.conftest import client, db, organization, project, user  # noqa: F401

from .conftest import save, skip_unless_capturing

pytestmark = skip_unless_capturing


def test_capture_platform_intelligence_and_runs(client, scripted, base, user, project, organization):  # noqa: F811
    h = auth(user.id)
    save("platform_me", client.get("/platform/users/me", headers=h))
    save("platform_organizations", client.get("/platform/organizations", headers=h))
    save("platform_organization", client.get(f"/platform/organizations/{organization.id}", headers=h))
    save("platform_members", client.get(f"/platform/organizations/{organization.id}/members", headers=h))
    save("platform_projects", client.get(f"/platform/organizations/{organization.id}/projects", headers=h))
    save("platform_project", client.get(f"/platform/projects/{project.id}", headers=h))

    save("intelligence_overview_empty", client.get(base, headers=h))
    _put_idea(client, base, user)
    run1 = _brief(client, base, user)
    save("intelligence_brief_run_not_ready", run1)
    save("intelligence_clarifications_open", client.get(f"{base}/clarifications?status=open", headers=h))
    open_q = client.get(f"{base}/clarifications?status=open", headers=h).json()
    client.post(
        f"{base}/clarifications/answers",
        headers=h,
        json={"answers": [{"question_id": q["id"], "answer": f"Answer for {q['id']}"} for q in open_q]},
    )
    run2 = _brief(client, base, user)
    save("intelligence_brief_run_waiting", run2)
    save("intelligence_overview", client.get(base, headers=h))
    save("intelligence_idea", client.get(f"{base}/idea", headers=h))
    save("intelligence_idea_revisions", client.get(f"{base}/idea/revisions", headers=h))
    save("intelligence_clarifications", client.get(f"{base}/clarifications", headers=h))
    for kind in ("requirements", "srs", "feasibility", "technology", "architecture"):
        r = client.get(f"{base}/artifacts/{kind}", headers=h)
        if r.status_code == 200:
            save(f"intelligence_artifact_{kind}", r)
    save("intelligence_artifact_versions", client.get(f"{base}/artifacts/requirements/versions", headers=h))
    save("intelligence_specification", client.get(f"{base}/specification", headers=h))
    md = client.get(f"{base}/srs/versions/1/markdown", headers=h)
    save("intelligence_srs_markdown", {"markdown": md.text})

    runs = save("runs_page", client.get(f"/v1/projects/{project.id}/runs", headers=h))
    run_id = runs["items"][0]["id"]
    detail = save("run_detail", client.get(f"/v1/projects/{project.id}/runs/{run_id}", headers=h))
    if detail.get("tasks"):
        task = detail["tasks"][0]
        save("run_task", client.get(f"/v1/projects/{project.id}/runs/{run_id}/tasks/{task['id']}", headers=h))
    ev = client.get(f"/v1/projects/{project.id}/runs/{run_id}/events", headers=h)
    save("run_events_raw", {"content_type": ev.headers.get("content-type"), "body": ev.text[:20000]})
    save("usage", client.get(f"/v1/projects/{project.id}/usage", headers=h))
    save("artifacts_page", client.get(f"/v1/projects/{project.id}/artifacts", headers=h))
    save("project_audit_logs", client.get(f"/platform/projects/{project.id}/audit-logs", headers=h))
    save("organization_audit_logs", client.get(f"/platform/organizations/{organization.id}/audit-logs", headers=h))
    save("budgets", client.get(f"/platform/organizations/{organization.id}/budgets", headers=h))
    save("agents_catalog", client.get("/v1/agents", headers=h))
    save("agent_detail", client.get("/v1/agents/release_analyst?version=1", headers=h))
