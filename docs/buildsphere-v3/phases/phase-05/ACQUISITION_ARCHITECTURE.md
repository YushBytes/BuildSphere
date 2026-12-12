# Phase 5 acquisition architecture

Status: implementation recorded; final verification and delivery results belong in the acceptance and test reports.

All sources enter the existing `repository_analysis@1` workflow. No second scheduler, snapshot store, intelligence engine or authentication system is introduced. `api.py` composes the acquisition router; platform modules do not import workflow modules.

| Input | Actual operation | Canonical source scope |
|---|---|---|
| Public GitHub | Fixed GitHub API hosts, repository metadata, verified immutable commit, bounded tarball | Included repository source at the verified revision |
| Authorized private GitHub | Same pipeline with a project-scoped managed repository secret resolved server-side | Isolated repository source; actual external credentials remain unverified |
| ZIP / TAR / TAR.GZ | Validate actual content, paths, entry types, counts, sizes and expansion before ingestion | Included archive source |
| Explicit browser folder | Read only selected files, exclude common dependency/cache directories, package a real UTF-8 ZIP with CRC32 | Archive source; no server filesystem path |
| OpenAPI / Swagger | Validate bounded UTF-8 JSON/YAML and preserve the supplied document in a deterministic archive | API declarations, not tested endpoints or server source |
| Public website / API URL | Public HTTPS GET, pinned DNS/TLS, bounded HTML/JSON/specification body | Public observations; private backend implementation unavailable |
| Reanalysis | Refer to an authorized immutable snapshot | Same source version, current compatible analysis engine |

GitHub preview verifies repository metadata and revision. Reported repository size is GitHub metadata, not a measured download size. The start request pins the verified commit; the worker resolves and verifies that immutable commit again. A moving branch does not silently change the selected bytes. The fixed codeload destination must match the exact repository and commit path; repository credentials are never forwarded there. Signed archive query parameters are internal transport data, not source provenance or frontend state.

Uploads use the existing artifact registry and worker. An idempotency key is checked against source type and archive checksum before registering another upload artifact; changed content conflicts. Content identity and analysis compatibility are separate. Cancellation is cooperative during entry/chunk reads, ingestion and parsing. A bounded network operation may finish before the next cancellation checkpoint.

Website acquisition follows no redirects, links, scripts, dependencies, submodules, LFS objects or external specification references. No git checkout, hook, project command, package installation, build or imported binary runs. A JSON response without a supported API specification is an observation rather than an invented endpoint inventory.
