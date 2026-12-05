"""Delivering a Recovery Engine repair: only a VERIFIED repair of exactly the verified revision is deliverable."""

from tests.recovery.conftest import (
    LINT_REPO,
    approve_current,
    findings,
    lint_from_files,
    quality_run,
    start_and_finish,
)
from tests.recovery.conftest import base as rbase
from tests.recovery.conftest import open_case as open_recovery

from .conftest import (
    approve_changeset,
    auth,
    base,
    connect,
    fake_repo,
    make_snapshot,
    open_case,
    put_policy,
    unique_repo,
)


def _repaired(client, emulator, db, project, user):
    emulator.scripts["lint.ruff"] = lint_from_files()
    snap = make_snapshot(db, project, LINT_REPO)
    q = quality_run(client, project, user, snap.id)
    assert q["gate_outcome"] == "FAIL"
    target = findings(client, project, user, q["id"], check_id="lint")
    case = open_recovery(client, project, user, {"quality_run_id": q["id"], "finding_ids": [target[0]["id"]]})
    return snap, q, case


def test_verified_repair_is_delivered_with_its_provenance(client, db, project, user, delivery):
    snap, _, rcase = _repaired(client, delivery, db, project, user)
    assert approve_current(client, project, user, rcase).status_code == 200
    final = start_and_finish(client, project, user, rcase["id"])
    assert final["state"] == "VERIFIED", final
    v = client.get(f"{rbase(project)}/cases/{rcase['id']}/verification", headers=auth(user.id)).json()
    owner, name = unique_repo()
    repo = connect(client, project, user, owner, name, snap.id)
    put_policy(client, project, user, repo["full_name"])
    case = open_case(
        client,
        project,
        user,
        {
            "quality_run_id": v["verification_quality_run_id"],
            "recovery_case_id": rcase["id"],
            "repository_id": repo["id"],
        },
    )
    assert case["state"] == "AWAITING_APPROVAL", case
    assert {c["check"] for c in case["eligibility"]["checks"] if c["ok"]} >= {"recovery_verified", "quality_gate"}
    cs = client.get(f"{base(project)}/cases/{case['id']}/changeset", headers=auth(user.id)).json()
    assert [f["path"] for f in cs["files"]] == ["app/core.py"] and "-import os" in cs["diffs"]["app/core.py"]
    pushed = approve_changeset(client, project, user, case)
    assert pushed["state"] == "PUSHED"
    assert b"import os\n" not in fake_repo().read_file(owner, name, pushed["commit_sha"], "app/core.py")
    rep = client.get(f"{base(project)}/cases/{case['id']}/report", headers=auth(user.id)).json()
    assert rep["chain"]["recovery"]["state"] == "VERIFIED"
    assert rep["chain"]["recovery"]["verification_quality_run_id"] == v["verification_quality_run_id"]


def test_unverified_repair_is_not_deliverable(client, db, project, user, delivery):
    snap, q, rcase = _repaired(client, delivery, db, project, user)
    owner, name = unique_repo()
    repo = connect(client, project, user, owner, name, snap.id)
    put_policy(client, project, user, repo["full_name"])
    case = open_case(
        client, project, user, {"quality_run_id": q["id"], "recovery_case_id": rcase["id"], "repository_id": repo["id"]}
    )
    assert case["state"] == "REJECTED"
    codes = {p["code"] for p in case["eligibility"]["problems"]}
    assert {"QUALITY_GATE_NOT_PASSED", "RECOVERY_NOT_VERIFIED"} <= codes
