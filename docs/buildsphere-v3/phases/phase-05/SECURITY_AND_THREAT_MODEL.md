# Phase 5 security and threat model

| Threat | Boundary / verification focus |
|---|---|
| SSRF / cloud metadata / DNS rebinding | HTTPS 443; reject URL credentials/fragments/control/query data for public metadata; validate every DNS result as public, connect to a vetted address with original-host TLS/SNI, no ambient proxy |
| Redirect credential leakage | Metadata redirects never followed; GitHub archive redirect only exact repository/commit on fixed codeload host; repository Authorization header only on fixed API host |
| Slow/large responses | Bounded DNS concurrency/deadline, HTTP connection/body deadline and byte caps; HTTP content decompression refused |
| Archive traversal/bombs/links | Validate content, NFC-normalized relative paths, duplicate paths, entry types, encryption, file count, compressed/decompressed/ratio budgets; no extraction to arbitrary filesystem |
| Untrusted code execution | No imported setup/build/hook/plugin/binary/command execution, dependency installation, recursive submodule/LFS or API-operation execution |
| Unsafe specifications | Safe YAML constructors, no aliases/anchors, duplicate-key/token/depth/size limits, bounded structural/schema extraction, no external reference fetch |
| Cross-tenant import/data access | Existing service key, identity, workspace/project permissions, independent source/artifact/graph/status checks and scoped CAS |
| Private repository credentials | Exact project scope, repository purpose, active state, no environment scope, owner/admin permission; resolve server-side, audit access, recheck at worker execution |
| Cancel/retry races | Existing fenced worker leases and transactional writes; callbacks during decompression/ingestion/parsing; stale workers cannot publish results |
| Sensitive source/prompt injection | Secret-bearing files withheld from parsing; pattern-based redaction/withholding; names-only environment evidence; source is untrusted data, not model or execution instructions |

Network limits are per request/process and worker configuration, not a claim of unlimited cluster-wide protection. OS DNS resolution is isolated behind bounded slots; timed-out resolver work retains its slot until it finishes. A cancelled request can wait for the bounded operation/checkpoint. No private-network acquisition exception was added for local testing.

Uploaded originals are retained authorized artifacts and may contain secret bytes. Detectors are pattern-based, not proof that arbitrary sensitive information cannot exist in source. Signatures omit constant initializer values and redact known credential patterns; derived HTML/API display metadata also redacts detected credentials without rewriting source identity/bytes. Schema summaries omit defaults/examples/enum values. Private-source credentials and real provider verification fixtures must never be published.

Actual external private GitHub authorization remains an open release gate. Auth0, social/passwordless account authentication, recovery and external abuse controls remain deferred mandatory/unverified. Full permanent erasure is not implemented: Phase 15 owns implementation and Phase 17 verification under the release checklist. Archive/restore does not erase source, derived artifacts or backups.
