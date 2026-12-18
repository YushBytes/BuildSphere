"""Seed the live browser preview test through the normal archive import API."""

import io
import json
import os
import zipfile
from pathlib import Path

from compose_sandbox_smoke import Client, check, wait_for


def main() -> None:
    client = Client("http://127.0.0.1:18000")
    wait_for(lambda: client.call("GET", "/health/ready")[0] == 200, "preview API readiness", timeout=45)
    client.user_id = client.json(
        "POST", "/platform/users", {"name": "Preview reviewer", "email": "preview@example.com"}, (201,)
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
    if os.environ.get("BUILDSPHERE_PREVIEW_MODERN_IMAGE"):
        project = client.json(
            "POST", f"/platform/organizations/{organization['id']}/projects", {"name": "Garden nursery"}, (201,)
        )
        archive = io.BytesIO()
        page = """<html><body style="margin:24px;font:18px system-ui;background:#f5f4ed;color:#173e32">
<h1>Garden nursery</h1>
<button onclick="this.textContent='JavaScript works'">Check plant availability</button>
<form method="post" action="/save">
<label>Plant name<input name="name"></label><button>Save plant</button>
</form><a href="/next">Visit greenhouse</a></body></html>"""
        server = """
const express = require('express');
const app = express();
let saved = '';
app.use(express.urlencoded({extended: false}));
app.get('/state', (request, response) => response.json({saved}));
app.get('/', (request, response) => response.send(PAGE));
app.post('/save', (request, response) => {
    const plant = String(request.body.name).replace(/[^a-z]/gi, '');
    saved = plant;
    response.send('<h1>Saved ' + plant + '</h1>');
});
app.get('/next', (request, response) => response.send('<h1>Greenhouse</h1>'));
app.listen(8080, '127.0.0.1');
""".replace("PAGE", json.dumps(page))
        with zipfile.ZipFile(archive, "w") as files:
            files.writestr("package.json", json.dumps({"main": "server.js", "dependencies": {"express": "5.3.0"}}))
            files.writestr("server.js", server)
        repository = f"/v1/projects/{project['id']}/repository"
        status, content = client.call("POST", f"{repository}/imports/archive", archive.getvalue(), "application/zip")
        check(status == 202, "the modern application was queued")
        run_id = json.loads(content)["id"]
        snapshot = wait_for(imported, "modern immutable version", timeout=90)
        destination.with_name("modern-fixture.json").write_text(
            json.dumps({"user": client.user_id, "project": project["id"], "version": snapshot})
        )


if __name__ == "__main__":
    main()
