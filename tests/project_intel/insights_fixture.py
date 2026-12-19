"""Owned disposable service: a deliberately broken health contract, never production data."""

SOURCE = {
    "requirements.txt": "Flask==3.1.3\n",
    "logic.py": "def status(broken):\n    return 'broken' if broken else 'ok'\n",
    "app.py": '''from flask import Flask, jsonify, request
from logic import status
app = Flask(__name__)
broken = True

@app.get('/')
def index():
    return """<!doctype html><html lang="en"><title>Orchard service</title>
    <main><h1>Service health</h1><button onclick="check()">Check service</button>
    <h2 id="status">Not checked</h2></main><script>
    async function check(){const r=await fetch('/health');const d=await r.json();
    document.querySelector('#status').textContent=d.status==='ok'?'Service healthy':'Service offline';}
    </script></html>"""

@app.get('/health')
def health():
    return jsonify(status=status(broken))

@app.post('/control')
def control():
    global broken
    broken = bool((request.get_json() or {}).get('broken'))
    return jsonify(changed=True)
''',
    "test_logic.py": """import unittest
from logic import status

class HealthContract(unittest.TestCase):
    def test_default_contract(self):
        # Deliberately failing owned fixture: default broken state violates this expectation.
        self.assertEqual(status(True), 'ok')
""",
}
