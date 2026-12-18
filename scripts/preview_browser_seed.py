"""Seed the live browser preview test through the normal archive import API."""

import io
import json
import zipfile
from pathlib import Path

from compose_sandbox_smoke import Client, check, wait_for


def main() -> None:
    client = Client("http://127.0.0.1:18000")
    wait_for(lambda: client.call("GET", "/health/ready")[0] == 200, "preview API readiness", timeout=45)
    client.user_id = client.json(
        "POST", "/platform/users", {"name": "Preview reviewer", "email": "preview@example.test"}, (201,)
    )["id"]
    organization = client.json("POST", "/platform/organizations", {"name": "Preview verification"}, (201,))
    project = client.json(
        "POST", f"/platform/organizations/{organization['id']}/projects", {"name": "Garden catalog"}, (201,)
    )
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as files:
        files.writestr(
            "index.html",
            "<html><head><style>h1{color:#14623a}</style></head><body>"
            "<main><h1>Garden catalog</h1><details><summary>Inventory</summary>Seasonal plants</details></main>"
            "</body></html>",
        )
    repository = f"/v1/projects/{project['id']}/repository"
    status, content = client.call("POST", f"{repository}/imports/archive", archive.getvalue(), "application/zip")
    check(status == 202, "the preview archive was queued for real import")
    run_id = json.loads(content)["id"]

    def imported():
        result = client.json("GET", f"{repository}/imports/{run_id}")
        return result.get("snapshot_id") if result["status"] == "completed" else None

    snapshot = wait_for(imported, "the immutable imported version", timeout=90)
    destination = Path("web/test-results-preview/fixture.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps({"user": client.user_id, "project": project["id"], "version": snapshot}))


if __name__ == "__main__":
    main()
