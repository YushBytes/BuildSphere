# Mandatory security and privacy requirements

Requirements apply across all future phases; existing control presence does not prove production security. See [source findings and limitations](phases/phase-00/SECURITY_AUDIT.md).

| Boundary | Required invariant | Verification / phase |
|---|---|---|
| Identity | Real configured providers, account linking, session expiry/revocation, secure cookies; dev identity refused in production | Real-provider and negative JWT/session tests; phases 1, 3 |
| Ownership | Every project/version/evidence/job authorized on server; no cross-user/project retrieval; retain internal isolation during account migration | Migration and multi-owner adversarial tests; phases 1, 4–17 |
| GitHub | Separate login from private repository authorization; least privilege, revocation and encrypted short-lived credential handling | Installation/permission/revocation tests; phases 3, 5 |
| Ingestion | Allowlisted acquisition, redirect/DNS validation, ZIP path/type/size/ratio limits, immutable SHA/hash pinning, no source execution | Archive/SSRF/rebinding/partial-import tests; phases 1, 5 |
| AI | Untrusted data separated from policy, validated citations and tool schemas, scoped actions, no automatic repair, no silent paid fallback | Injection/grounding/stale-context/permission tests; phases 1, 6–15 |
| Execution | Untrusted workloads off control plane, verified strong isolation, private origins/gateway, no host mounts/socket, bounded network/resources/time, cancel/cleanup | Dedicated runtime assessment and independent security gate; phase 10 |
| Browser tests | Authorized target and actions, disposable test identity/data, no purchases/messages/CAPTCHA bypass/production mutations without permission | Allowlist and side-effect boundary tests; phase 11 |
| API tests | Authorized credentials, ownership and target; bounded requests/load; no fabricated traces; side effects explicitly scoped | SSRF/redirect/auth/workload checks; phase 12 |
| Evidence | Source/runtime/test/inference distinctions, immutable references, hash verification, contradictory/unknown states | Version mismatch/tamper/dedup/lifecycle tests; phases 1, 13–15 |
| Secrets/privacy | No keys in browser bundles, logs, screenshots or exports; bounded retention/deletion; raw audio off by default | Redaction, erase, retention and bundle checks; all applicable phases |
| Supply chain | Pinned dependencies/weights/assets, current advisory checks, reviewed licenses and lifecycle scripts | CI/SBOM/license gates; phases 1, 2, 9, 17 |

Static analysis never imports, builds, installs or executes analyzed source. Unknown isolation or unsupported stacks disable preview. Docker unit mocks are not runtime security evidence. A private preview is neither public hosting nor production certification. Diagnose observed failures without asserting unobserved internal traces or resolved findings solely from changed code.

Future security gates also require credential rotation/revocation, CSRF/origin policy for authenticated actions, rate limits, request sizes, SQL/serialization validation, safe artifact paths, private preview origin separation, audit logs, deletion of dependent source/evidence and backup retention. Do not remove tenant checks to hide workspace UI. Browser and API workers are separate outbound threat surfaces from GitHub ingestion.


## Phase 1 shared intelligence

Phase 1 reauthorizes explanation jobs in the worker, checks exact scope before source retrieval, validates supplied citation keys and restricts local model traffic to the approved loopback origin. [Security verification](phases/phase-01/SECURITY_VERIFICATION.md)
