"""
The Boom orchestration engine.

Phase 3 replaced the original fixed four-stage LaunchPad pipeline with a
durable task engine (src/boom/engine): registered, versioned workflows of
tasks with dependencies, task-level leases and fencing, bounded retries,
deadlines, durable cancellation and ordered events.

src/boom/models, repositories and schemas keep the legacy run tables
readable as history; nothing writes them any more. Boom imports only the
public Intelligence contract package. See docs/architecture/boom-engine.md.
"""
