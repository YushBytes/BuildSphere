# ADR-006: Version new APIs under `/v1`; keep existing routes unchanged

- **Status:** Accepted (2026-12-03)
- **Context:** Existing endpoints are unversioned: the original AI routes (`/parse-intent`, …) and the platform routes (`/platform/...`). Intelligence introduces a substantial new API that clients will depend on.

## Decision

- New APIs are served under a version prefix. Intelligence lives at `/v1/projects/{project_id}/intelligence/...`.
- Existing routes keep their paths, so there is no breaking change for current clients. They are treated as the unversioned legacy surface and may be mirrored under `/v1` when they are next substantially revised.
- Intelligence routes reuse the platform's dependencies (`require_api_key`, `get_current_user`, `get_authorized_project`), so authorization is identical across both surfaces.

## Consequences

- Two URL styles coexist for now; the API documentation states which is which.
- A future `/v2` can run alongside `/v1`.
