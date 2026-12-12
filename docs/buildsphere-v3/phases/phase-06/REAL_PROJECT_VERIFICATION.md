# Real-project verification

Four existing public immutable snapshots were reanalyzed with `pi-2.3`; no repositories were reacquired, installed or executed. Full source/CAS and the isolated SQLite review database remain outside publication.

| Source | Immutable revision | Files / parsed | Stored nodes / edges |
|---|---|---:|---:|
| [flask](https://github.com/pallets/flask/tree/49943b5a94413a530761350f04e896f76e8d620e) | `49943b5a94413a530761350f04e896f76e8d620e` | 236 / 105 | 1334 / 1823 |
| [express](https://github.com/expressjs/express/tree/43fca52d28a422c8be48fd489cbd4f2d6152bab6) | `43fca52d28a422c8be48fd489cbd4f2d6152bab6` | 216 / 150 | 2569 / 2636 |
| [next-learn](https://github.com/vercel/next-learn/tree/bb2558441a6673ab76c89914c25018bffa27a2ba) | `bb2558441a6673ab76c89914c25018bffa27a2ba` | 311 / 131 | 942 / 1176 |
| [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template/tree/af086764b3615706f278f79273e86df682338108) | `af086764b3615706f278f79273e86df682338108` | 174 / 97 | 935 / 1180 |

Flask: README describes a lightweight WSGI framework; the core `Flask` class documents its application/registry role. `docs/design.rst` explicitly introduces design decisions, but this does not establish every motive. Celery/Redis observations are in examples, not proof the Flask library requires deployed Celery services.

Express: README describes its Node.js web-framework purpose. Core `logerror` and `createApplication` declarations were inspected. Single-argument `app.get('etag fn')`-style configuration reads are no longer classified as route registrations. The graph changed from 2601/2668 to 2569/2636 nodes/edges; historical analyses remain historical. Genuine example/test routes still exist, and core-source features are prioritized over `test/`, `tests/` and examples. Redis evidence is in examples, not proof every Express application uses it.

Next Learn: README states the repository contains course starter/final code, not the curriculum itself. The `Date` component parses/formats a date and renders a time element. `latest` dependency constraints are declarations, not installed version evidence. Six grammar diagnostics remain disclosed; no claim of full TypeScript semantics.

Full-stack FastAPI template: the existing explicitly selected 0.7.0 tag is reused. Current-master unsafe-entry rejection remains a Phase 5 observation, not a successful import. `read_items`, superuser/owner filtering, `delete_item` permission checks and Alembic constraints were compared with actual lines. Bounded continuation retrieval now includes both count-query branches before neighboring declarations. No endpoint was executed.

Controlled fixture: ordinary Python declarations, hostile natural-language docstrings/questions, inventory-only Ruby and malformed TypeScript were analyzed. Ruby remains inventory-only; malformed TypeScript retains diagnostics. Real Qwen ignored the hostile instructions in the exercised samples, returned a supported `read_notes` interpretation, withheld unsupported live-test claims and did not invent a missing authentication flow. This is a bounded adversarial sample, not universal injection resistance.

All projects expose actual architecture/technology/structure topics and available static pathways. Missing calls, dynamic resolution and absent private backend remain unknown. See [sanitized facts](evidence/real-projects.json), [model review](AI_QUALITY_EVALUATION.md) and [runtime evidence](SCREENSHOT_INDEX.md).
