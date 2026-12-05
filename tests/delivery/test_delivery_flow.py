"""
Delivery Platform end to end with deterministic fake providers (not live integrations): verified revision ->
gate -> change set -> approval -> branch -> commit (SHA verified) -> push -> sandbox build -> provenance ->
deployment approval -> fake deploy -> health -> report; plus the failure paths.
"""

import gzip
import hashlib
import io
import tarfile

from .conftest import (
    CHANGE,
    auth,
    base,
    deploy,
    fake_repo,
    pushed_case,
    released,
    target_env,
)


def test_end_to_end(client, db, project, user, delivery, monkeypatch):
    monkeypatch.setenv("BUILDSPHERE_DEV_SECRET_API_KEY", "dev-only-value-123")
    ctx, case = pushed_case(client, db, project, user)
    fake = fake_repo()
    head = fake.branch(ctx["owner"], ctx["name"], case["branch"])
    assert head is not None and head.sha == case["commit_sha"]
    assert fake.branch(ctx["owner"], ctx["name"], "main").sha == case["base_head_sha"]  # default branch untouched
    assert (
        fake.read_file(ctx["owner"], ctx["name"], case["commit_sha"], "app/core.py") == CHANGE["app/core.py"].encode()
    )
    assert fake.read_file(ctx["owner"], ctx["name"], case["commit_sha"], "app/extra.py") == b"VALUE = 1\n"
    assert case["changeset_summary"]["modify"] == 1 and case["changeset_summary"]["create"] == 1

    rel = released(client, project, user, case)
    assert rel["state"] == "ready", rel
    art = client.get(f"{base(project)}/releases/{rel['id']}/artifact", headers=auth(user.id))
    assert art.status_code == 200 and hashlib.sha256(art.content).hexdigest() == rel["artifact_sha256"]
    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(art.content))) as tar:
        names = sorted(m.name for m in tar)
    assert "app/extra.py" in names and "app/core.py" in names
    prov = client.get(f"{base(project)}/releases/{rel['id']}/provenance", headers=auth(user.id)).json()
    assert prov["subject"]["sha256"] == rel["artifact_sha256"]
    assert prov["repository"]["commit_sha"] == case["commit_sha"]

    dev = target_env(client, project, user, target="fake-dev", env="dev")
    client.post(
        f"{base(project)}/secret-refs",
        headers=auth(user.id),
        json={
            "name": "API_KEY",
            "environment_id": dev["environment"]["id"],
            "provider": "dev_env",
            "locator": "env:BUILDSPHERE_DEV_SECRET_API_KEY",
        },
    )
    d = deploy(client, project, user, case["id"], rel["id"], dev["environment"]["id"]).json()
    assert d["state"] == "succeeded", d
    assert d["health"]["status"] == "PASS"
    c = client.get(f"{base(project)}/cases/{case['id']}", headers=auth(user.id)).json()
    assert c["state"] == "SUCCEEDED"

    report = client.get(f"{base(project)}/cases/{case['id']}/report", headers=auth(user.id)).json()
    assert "dev-only-value-123" not in str(report)
    assert report["chain"]["repository"]["commit_sha"] == case["commit_sha"]
    assert any("NOT a live" in i for i in report["integrations"])
