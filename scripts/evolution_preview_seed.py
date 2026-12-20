"""Import three owned versions for the real gVisor evolution walkthrough."""

import io
import json
import zipfile
from pathlib import Path

from insights_preview_seed import Client, check, wait_for

from tests.project_intel.insights_fixture import SOURCE


def main():
    client = Client("http://127.0.0.1:18000")
    client.user_id = client.json(
        "POST", "/platform/users", {"name": "Evolution reviewer", "email": "evolution-review@example.com"}, (201,)
    )["id"]
    org = client.json("POST", "/platform/organizations", {"name": "Evolution verification"}, (201,))
    project = client.json(
        "POST", f"/platform/organizations/{org['id']}/projects", {"name": "Orchard evolution"}, (201,)
    )
    root = f"/v1/projects/{project['id']}/repository/imports"
    versions = []
    for index in range(3):
        data = io.BytesIO()
        app = SOURCE["app.py"]
        if index == 1:
            app = app.replace("broken = True", "broken = False", 1)
            app = app.replace("Not checked", "Service healthy", 1)
            app += "\n@app.get('/version')\ndef revision():\n    return jsonify(version=2)\n"
        with zipfile.ZipFile(data, "w") as archive:
            for name, content in {**SOURCE, "app.py": app, "README.md": f"Orchard revision {index + 1}"}.items():
                archive.writestr(name, content)
        status, raw = client.call("POST", root + "/archive", data.getvalue(), "application/zip")
        check(status == 202, "evolution archive queued")
        run_id = json.loads(raw)["id"]

        def completed(run_id=run_id):
            row = client.json("GET", f"{root}/{run_id}")
            return row.get("snapshot_id") if row["status"] == "completed" else None

        versions.append(wait_for(completed, "completed immutable version", timeout=90))
    target = Path("web/test-results-preview/evolution-fixture.json")
    target.write_text(
        json.dumps({"user": client.user_id, "project": project["id"], "versions": versions}), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
