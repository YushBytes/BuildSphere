"""A controlled, actual Flask/SQLite API. Disposable tokens are test data only."""

APP = """
import os, sqlite3, time
from flask import Flask, request, jsonify
app=Flask(__name__)
database=os.environ.get('BUILDSPHERE_SQLITE_PATH','/tmp/preview.db')
with sqlite3.connect(database) as db:
    db.execute('CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, name TEXT, owner TEXT)')
broken=False
def identity():
    tokens={'Bearer disposable-primary-token':'primary','Bearer disposable-other-token':'other'}
    return tokens.get(request.headers.get('Authorization'))
@app.get('/')
@app.get('/health')
def health():
    return jsonify(status='broken' if broken else 'ok',service='Controlled nursery API')
@app.post('/control')
def control():
    global broken
    if identity()!='primary': return jsonify(error='forbidden'),403
    broken=bool((request.get_json(silent=True) or {}).get('broken'))
    return jsonify(changed=True)
@app.post('/items')
def create_item():
    owner=identity()
    if not owner: return jsonify(error='unauthorized'),401
    name=(request.get_json(silent=True) or {}).get('name')
    if not isinstance(name,str) or len(name)<2 or len(name)>80: return jsonify(error='invalid_name'),422
    with sqlite3.connect(database) as db:
        cursor=db.execute('INSERT INTO items(name,owner) VALUES (?,?)',(name,owner))
        item_id=cursor.lastrowid
    return jsonify(id=item_id,name=name),201
@app.get('/items/<int:item_id>')
def get_item(item_id):
    owner=identity()
    if not owner: return jsonify(error='unauthorized'),401
    with sqlite3.connect(database) as db:
        row=db.execute('SELECT name,owner FROM items WHERE id=?',(item_id,)).fetchone()
    if not row: return jsonify(error='not_found'),404
    if row[1]!=owner: return jsonify(error='forbidden'),403
    return jsonify(id=item_id,name=row[0])
@app.get('/protected')
def protected():
    if not identity(): return jsonify(error='unauthorized'),401
    if identity()!='primary': return jsonify(error='forbidden'),403
    return jsonify(owner='primary',token=request.headers.get('Authorization'))
@app.get('/slow')
def slow():
    time.sleep(1)
    return jsonify(status='ok')
"""
SOURCE = {"requirements.txt": "Flask==3.1.3\n", "app.py": APP}
SPEC = {
    "openapi": "3.1.0",
    "info": {"title": "Controlled API", "version": "1"},
    "paths": {
        "/health": {
            "get": {
                "summary": "Read API health",
                "responses": {
                    "200": {
                        "description": "Health",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["status", "service"],
                                    "properties": {"status": {"type": "string"}, "service": {"type": "string"}},
                                }
                            }
                        },
                    }
                },
            }
        },
        "/items": {
            "post": {
                "summary": "Create a disposable item",
                "requestBody": {
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["name"],
                                "properties": {"name": {"type": "string", "minLength": 2}},
                            }
                        }
                    }
                },
                "responses": {
                    "201": {
                        "description": "Created",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["id", "name"],
                                    "properties": {"id": {"type": "integer"}, "name": {"type": "string"}},
                                }
                            }
                        },
                    }
                },
            }
        },
    },
}


def assertion(kind="json_equals", pointer="/status", expected="ok", schema=None):
    return {"kind": kind, "pointer": pointer, "expected": expected, "schema_value": schema or {}}


def step(
    title="Validate health",
    method="GET",
    path="/health",
    identity="none",
    body=None,
    status=200,
    checks=None,
    category="contract",
):
    return {
        "title": title,
        "method": method,
        "path": path,
        "identity": identity,
        "body": body,
        "expected_status": status,
        "assertions": checks or [assertion()],
        "category": category,
    }
