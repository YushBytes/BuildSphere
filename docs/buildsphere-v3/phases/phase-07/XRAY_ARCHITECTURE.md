# Project X-Ray architecture

X-Ray projects the existing immutable inventory, graph and Phase 6 understanding into exactly three primary modes: Product, Journey and Architecture. It does not own another graph database, source index, model provider or workflow engine.

## Boundaries

`src/project_intel/xray.py` performs SQL source-path aggregation and paginated entity retrieval. `graph.py` supplies bounded frontier traversal and directed path reconstruction. `src/workflows/xray_api.py` validates the authorized project, explicit snapshot and ready analysis before calling these services. Existing graph detail, source preview, comparison and explanation APIs remain in use.

`web/src/lib/api/xray.ts` uses the shared browser-to-backend proxy. No service credential reaches the browser. Query keys include project, version, analysis and relevant filters. Abort signals propagate to the shared HTTP client. React Query separates scopes; changing analysis remounts the experience and clears transient selection/path state.

The new workbench has a source-boundary navigator, a central spatial scene, a contextual evidence inspector and an accessible source list. The existing Three.js renderer owns GPU allocation, picking, camera controls and disposal. New X-Ray layouts use optional vertical positions; existing Observatory layouts retain their original defaults.

## Local operation

Explicit development identity remains visibly unverified. Auth0, account OAuth, passwordless email, recovery and external abuse protection remain mandatory deferred release requirements. No external provider, deployment or paid service is configured. Imported public and controlled source is inspected, never executed.

See [API and data](API_AND_DATA.md), [renderer](RENDERER_ARCHITECTURE.md), [security](SECURITY_AND_THREAT_MODEL.md) and [acceptance](ACCEPTANCE.md).
