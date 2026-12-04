# Project Intelligence security

_Phase 5, 2026-12-04._ BuildSphere is **not production-ready** (see [`SECURITY_OVERVIEW.md`](SECURITY_OVERVIEW.md)). Imported repositories are **untrusted input**. This page maps each requirement to its control and evidence. The tests are in `tests/project_intel` unless noted.

| # | Requirement | Control | Evidence |
|---|---|---|---|
| 1–5 | No repository code, shell, package installation, arbitrary Python or Docker execution | Parsing only (`ast.parse` never runs code). `setup.py`, `package.json` scripts and Dockerfiles are listed, never run. AST guard forbids `subprocess`, `importlib`, `pickle`, `marshal`, `runpy`, `ctypes`, `multiprocessing`, sockets, HTTP clients and `eval`/`exec`/`compile` in `src/project_intel` | `test_project_intelligence_never_executes_or_reaches_arbitrary_networks`, `test_analysis_never_executes_code`, `test_unsafe_or_invalid_manifests_are_not_executed_or_trusted` |
| 6–8 | No arbitrary network fetching; GitHub hosts and endpoints restricted; no unsafe redirects | URLs must match `https://github.com/<owner>/<repo>`. Requests are built from fixed templates to `https://api.github.com/repos/...`. urllib never follows redirects. The only hop accepted is the tarball redirect: HTTPS, exactly `codeload.github.com`, default port, no credentials, same owner/repository and commit. Anything else is refused before contact | `test_only_canonical_public_github_urls_are_accepted`, `test_tarball_redirects_are_strictly_validated`, `test_tarball_download_is_size_limited_and_a_second_redirect_is_refused`, `test_the_real_transport_never_follows_redirects_itself`, `test_client_only_builds_repository_endpoints` |
| 9 | No raw credentials in inputs or persistence | Anonymous GitHub access only. Request models forbid extra fields (a `token` gives 422). Private imports return 501. Secret-bearing files are never stored | `test_input_validation`, `test_private_repositories_are_refused` |
| 10 | No secret exposure in reports, events or logs | Secret matches are stored as `{kind, path, line, value: "[redacted]"}`. Secret-bearing files are listed by name, never read. Event payloads are scrubbed (Boom) | `test_findings_have_rules_lines_and_redacted_secrets`; full-pipeline test asserts the planted key appears in no report or document |
| 11 | Archive extraction safe against traversal and exhaustion | No extraction at all. Paths are validated (no `..`, absolute, drive, backslash or control characters). Links and devices are rejected. Per-entry, total, count and ratio limits apply to bytes actually decompressed. Encrypted entries are rejected | `test_zip_path_traversal_is_rejected`, `test_unsafe_entry_names_are_rejected_directly`, `test_zip_symlinks_are_rejected`, `test_tar_links_and_special_files_are_rejected`, `test_zip_bombs_are_stopped_by_the_ratio_and_total_limits`, `test_a_malicious_archive_fails_the_import_safely` |
| 12 | File and graph size limits | `PI_MAX_*` settings; graph truncation by priority, reported | `test_snapshot_limits`, `test_graph_limits_truncate_by_priority`, `test_oversized_uploads_are_rejected_before_buffering` |
| 13–14 | Tenant isolation; project authorization on every operation | Every route depends on project authorization. Snapshot, analysis and artifact ids are checked against the path project. Blob stores are per project | `test_everything_is_tenant_isolated` |
| 15 | LLM usage always metered | Analysis makes no LLM calls (the ledger stays empty). The repository analyst runs through the metered Agent Runtime | full-pipeline and agent tests |
| 16 | Provider errors sanitized | GitHub errors map to stable codes and fixed messages. Unexpected handler errors become `HANDLER_ERROR` | `test_github_errors_are_classified`, `test_a_failed_step_can_be_resumed…` (asserts no internal detail) |
| 17–18 | Agent tools read-only; no file modification | The three repository tools are non-mutating, need no approval and hold only `repository.metadata.read`. No tool writes repository content | `test_repository_tools_are_read_only` |
| 19 | Snapshot integrity verified | The blob store re-hashes on every read. Manifest hash is the snapshot identity | `test_blob_store_detects_tampering`, `test_manifests_are_order_independent_and_content_sensitive` |
| 20 | Artifact integrity verified | Reports and documents are read through the artifact registry, which re-hashes (409 on mismatch) | Phase 3 artifact tests; report endpoints |
| 21 | Cancellation and deadlines | Per-file cancellation check during ingestion; Boom deadlines and cancellation | `test_cancelling_an_import` |
| 22 | Stale workers cannot write | Every step write runs `holds_lease` under the run lock in the same transaction | `test_a_stale_worker_cannot_write_analysis_results` |
| 23–24 | Repository content is data; prompt injection cannot override policies | Agents receive only structured analysis data (names, paths, ids, counts), never raw file text. Tool policy is enforced in code (ADR-013) | `test_repository_analyst_cites_real_evidence` asserts README injection text never reached the model |
| 25 | Private repositories deferred | `501` endpoint; `private` repositories refused at import | `test_input_validation`, `test_private_repositories_are_refused` |

## Residual risks and limitations

1. **The tarball strategy passes secret-bearing files through memory.** Their bytes are discarded on inspection and never stored, read or analyzed. The `api` strategy never downloads them.
2. **Lexical secret detection** finds common token formats and assignments, and misses others. It is not a substitute for a secret scanner with verification.
3. **Heuristic analyzers** (JS/TS, SQL, Gradle) can miss or misattribute constructs. Results are labelled `heuristic`.
4. **Resource use** is bounded by configuration. Defaults suit small and medium repositories. Very large repositories fail cleanly with limit codes.
5. **Anonymous GitHub access** is subject to GitHub's unauthenticated rate limits. Rate limiting is retried by Boom with backoff.
6. **Identity** is the unverified development stub (ADR-012). Any project member can start imports, which consume storage within the limits.
7. **Repeated uploads with the same Idempotency-Key** store a new copy of the archive's metadata (the blob is content-addressed) even though the run is reused.
