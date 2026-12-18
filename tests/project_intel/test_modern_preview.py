# ruff: noqa: F811
"""Actual package profiles and isolated browser interaction over the private API."""

import json
import os
import time
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from src.config import get_settings
from src.platform.models import MembershipRole
from src.platform.repositories import organizations
from src.project_intel.preview import modern_recipe
from src.sandbox.preview import PreviewRuntime

from .test_private_preview import imported
from .test_workflow_api import auth, wired  # noqa: F401

PAGE = """<html><body style="margin:0">
<button style="position:absolute;left:20px;top:20px;width:200px;height:60px"
 onclick="this.textContent='JavaScript works'">Run JavaScript</button>
<form method="post" action="/save">
<input name="name" aria-label="Plant name"
 style="position:absolute;left:20px;top:100px;width:200px;height:40px">
<button style="position:absolute;left:20px;top:160px;width:200px;height:50px">Save plant</button>
</form><a style="position:absolute;left:20px;top:240px" href="/next">Next page</a>
<p id="network" style="position:absolute;top:300px"></p>
<script>
fetch('http://169.254.169.254/latest/meta-data/').then(() => {
    document.getElementById('network').textContent = 'Unexpected external access';
}).catch(() => { document.getElementById('network').textContent = 'External network blocked'; });
</script></body></html>"""
EXPRESS = {
    "package.json": json.dumps({"main": "server.js", "dependencies": {"express": "5.3.0"}}),
    "server.js": """
const express = require('express');
const app = express();
let saved = '';
app.use(express.urlencoded({extended: false}));
app.get('/state', (request, response) => response.json({saved}));
app.post('/save', (request, response) => {
    saved = request.body.name;
    response.send('Saved ' + saved);
});
app.get('/next', (request, response) => response.send('Next page'));
app.get('/', (request, response) => response.send(PAGE));
app.listen(8080, '127.0.0.1');
""".replace("PAGE", json.dumps(PAGE)),
}
FLASK = {
    "requirements.txt": "Flask==3.1.3\n",
    "app.py": """
from flask import Flask, request
app = Flask(__name__)
saved = ''
@app.get('/')
def index():
    return PAGE
@app.get('/state')
def state():
    return {'saved': saved}
@app.post('/save')
def save():
    global saved
    saved = request.form['name']
    return 'Saved ' + saved
@app.get('/next')
def next_page():
    return 'Next page'
""".replace("PAGE", repr(PAGE)),
}
VITE = {
    "package.json": json.dumps(
        {
            "type": "module",
            "dependencies": {"vite": "7.3.8", "react": "19.3.1", "react-dom": "19.3.1"},
            "devDependencies": {"@vitejs/plugin-react": "5.2.0", "typescript": "7.1.2"},
        }
    ),
    "vite.config.ts": """
import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({plugins: [react()]});
""",
    "index.html": '<div id="root"></div><script type="module" src="/main.jsx"></script>',
    "main.jsx": """
import React from 'react';
import {createRoot} from 'react-dom/client';
function App() {
    const [count, setCount] = React.useState(0);
    return <button style={{position:'absolute',left:20,top:20,width:200,height:60}}
        onClick={() => setCount(count + 1)}>Count {count}</button>;
}
createRoot(document.getElementById('root')).render(<App/>);
""",
}


@pytest.mark.parametrize("files,stack", [(EXPRESS, "express"), (FLASK, "flask"), (VITE, "vite")])
def test_curated_detection(files, stack):
    assert modern_recipe(files)[0] == stack
    if stack != "flask":
        bad = dict(files)
        bad["package.json"] = '{"dependencies":{"express":"https://untrusted.example/pkg.tgz"}}'
        assert modern_recipe(bad)[0] is None


@pytest.mark.skipif(
    not os.environ.get("BUILDSPHERE_PREVIEW_MODERN_IMAGE"), reason="requires curated image and real runsc"
)
@pytest.mark.parametrize("files,stack", [(EXPRESS, "express"), (FLASK, "flask"), (VITE, "vite")])
def test_actual_modern_application_browser(client, wired, project, user, other_user, db, monkeypatch, files, stack):
    original_remove = PreviewRuntime.remove_preview

    def report_and_remove(adapter, run_id):
        print("Runtime before cleanup:", adapter.logs(run_id))
        return original_remove(adapter, run_id)

    monkeypatch.setattr(PreviewRuntime, "remove_preview", report_and_remove)
    settings = get_settings()
    configured = replace(
        settings,
        sandbox_images={**settings.sandbox_images, "preview-modern": os.environ["BUILDSPHERE_PREVIEW_MODERN_IMAGE"]},
    )
    monkeypatch.setattr("src.sandbox.preview.get_settings", lambda: configured)
    monkeypatch.setattr(PreviewRuntime, "configured", classmethod(lambda cls: cls()))
    version = imported(client, project, user, files)
    organizations.add_member(
        db, organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
    )
    db.commit()
    root = f"/v1/projects/{project.id}/preview"
    headers = auth(user.id)
    data = {"version_id": version}
    plan = client.get(f"{root}/versions/{version}", headers=headers).json()
    assert plan["stack"] == stack and plan["runtime"]["available"] and not plan["blockers"], plan
    began = time.monotonic()
    started = client.post(f"{root}/runs", json=data, headers=headers)
    assert started.status_code == 202, started.text
    run = started.json()["id"]
    route = f"{root}/runs/{run}/browser"

    def act(**command):
        response = client.post(route, json={**data, "width": 1280, **command}, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    try:
        assert client.get(f"{root}/runs/current", headers=headers).json()["stage"] == "running"
        limits = json.loads(PreviewRuntime()._cli(["inspect", PreviewRuntime.name_for(run)]).stdout)[0]["HostConfig"]
        assert limits["Runtime"] == "runsc" and limits["NetworkMode"] == "none"
        assert limits["Memory"] == limits["MemorySwap"] == 1024 * 1024**2 and limits["PidsLimit"] == 256
        assert limits["ReadonlyRootfs"] and not limits["Binds"] and not limits["PortBindings"]
        assert client.post(route, json=data, headers=auth(other_user.id)).status_code in {403, 404}
        assert client.post(route, json={"version_id": str(uuid4())}, headers=headers).status_code == 404
        assert client.post(route, json={**data, "path": "//169.254.169.254"}, headers=headers).status_code in {422, 502}
        initial = act(action="navigate", path="/")
        clicked = act(action="click", x=40, y=40)
        assert clicked["image"] != initial["image"]
        assert ("Count 0" if stack == "vite" else "Run JavaScript") in initial["text"]
        assert ("Count 1" if stack == "vite" else "JavaScript works") in clicked["text"]
        evidence = Path("outputs/phase101")
        evidence.mkdir(parents=True, exist_ok=True)
        (evidence / f"runtime-{stack}.json").write_text(
            json.dumps(
                {
                    "stack": stack,
                    "run_id": run,
                    "version_id": version,
                    "start_to_interaction_ms": round((time.monotonic() - began) * 1000),
                    "navigation_ms": initial["latency_ms"],
                    "click_ms": clicked["latency_ms"],
                }
            )
        )
        if stack != "vite":
            assert "External network blocked" in initial["text"]
            act(action="click", x=40, y=115)
            act(action="type", text="orchid")
            act(action="click", x=40, y=180)
            observed = client.post(
                f"{root}/runs/{run}/observe", json={**data, "path": "/state"}, headers=headers
            ).json()
            assert "orchid" in observed["document"], observed
            act(action="navigate", path="/next")
            probe = f"{root}/runs/{run}/probe"
            command = {
                **data,
                "path": "/save",
                "method": "POST",
                "body": "name=basil",
                "content_type": "application/x-www-form-urlencoded",
            }
            assert client.post(probe, json=command, headers=auth(other_user.id)).status_code == 404
            assert "basil" in client.post(probe, json=command, headers=headers).json()["body"]
        if os.environ.get("BUILDSPHERE_PREVIEW_AI") and stack == "flask":
            diagnosis = client.post(f"{root}/runs/{run}/diagnose", json=data, headers=headers)
            assert diagnosis.status_code == 200, diagnosis.text
            assert "R1" in diagnosis.json()["citations"]
            assert diagnosis.json()["hypothesis"].rstrip().endswith((".", "?", "!"))
            assert diagnosis.json()["next_check"].rstrip().endswith((".", "?", "!"))
            (evidence / "runtime-diagnosis.json").write_text(json.dumps(diagnosis.json(), indent=2))
    finally:
        print("Isolated runtime output:", PreviewRuntime().logs(run))
        stopped = client.post(f"{root}/runs/{run}/stop", json=data, headers=headers)
        assert stopped.json()["stage"] == "stopped"
        assert not PreviewRuntime().running(run)
        assert client.post(route, json=data, headers=headers).status_code == 409
        assert client.post(f"{root}/runs/{run}/probe", json=data, headers=headers).status_code == 409
    restart = client.post(f"{root}/runs", json=data, headers=headers)
    assert restart.status_code == 202, restart.text
    restarted = restart.json()["id"]
    assert restarted != run
    try:
        if stack != "vite":
            reset = client.post(f"{root}/runs/{restarted}/probe", json={**data, "path": "/state"}, headers=headers)
            assert reset.status_code == 200 and json.loads(reset.json()["body"]) == {"saved": ""}
    finally:
        assert client.post(f"{root}/runs/{restarted}/stop", json=data, headers=headers).json()["stage"] == "stopped"
