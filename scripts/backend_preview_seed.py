"""Seed a controlled Flask/SQLite API through actual authenticated import APIs."""

import io
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from compose_sandbox_smoke import Client, check, wait_for

from tests.project_intel.backend_fixture import SOURCE, SPEC


def main():
    client = Client("http://127.0.0.1:18000")
    client.user_id = client.json(
        "POST", "/platform/users", {"name": "Backend reviewer", "email": "backend-review@example.com"}, (201,)
    )["id"]
    org = client.json("POST", "/platform/organizations", {"name": "Backend verification"}, (201,))
    project = client.json(
        "POST", f"/platform/organizations/{org['id']}/projects", {"name": "Nursery service contracts"}, (201,)
    )
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, content in SOURCE.items():
            archive.writestr(name, content)
    root = f"/v1/projects/{project['id']}"
    status, body = client.call("POST", root + "/repository/imports/archive", data.getvalue(), "application/zip")
    check(status == 202, "the controlled API archive was queued")
    run = json.loads(body)["id"]

    def imported():
        result = client.json("GET", root + "/repository/imports/" + run)
        return result.get("snapshot_id") if result["status"] == "completed" else None

    version = wait_for(imported, "controlled API immutable version", timeout=90)
    profiles = {}
    for alias in ["primary", "other"]:
        secret = client.json(
            "POST",
            root + "/secrets",
            {"name": "BACKEND_" + alias.upper(), "purpose": "other", "value": "disposable-" + alias + "-token"},
            (201,),
        )
        profiles[alias] = "secret:" + secret["id"]
    target = Path("web/test-results-preview/backend-fixture.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(
            {"user": client.user_id, "project": project["id"], "version": version, "profiles": profiles, "spec": SPEC}
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
