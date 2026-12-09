# Security review

This is an implementation and regression review, not an independent penetration test or production certification.

| Boundary | Implemented control | Evidence |
| --- | --- | --- |
| Identity and tenant | Existing API key plus current user/project authorization; worker-time reauthorization | Preserved cross-system security CI and source/turn/decision substitution tests |
| Personal conversations | Project/person-scoped history, cancel, clear and private streaming | Foreign owner denied; generic cancellation cannot bypass ownership; membership revocation stops snapshots |
| Shared memory | Human opt-in, three current project notes, no private conversation aggregation | Journal tenant/replay/credential tests; memory default-off and explicit inclusion checks |
| Source | Immutable authorized inventory, hash verification, 256 KiB file cap, 120-line windows and credential withholding | Actual source reads, regression tests and withheld-source browser state |
| AI output | Untrusted input instructions, typed search, bounded answer, screened complete paragraphs and final output | Split-credential, cancellation, task fencing and provider failure tests |
| Cost and repetition | Existing ledger reserves provider attempts; streaming never retries partial output; UUID/domain idempotency | Metering tests; two real attempts before and after later local checks |
| Decision revisions | Append-only routes, exact replay, authorized optional evidence, audit IDs and one successor | API/database tests and actual create/revise/reload |
| Comparison | Both snapshots/project analyses authorized; compatible analyzer versions; SQL paging and bounded source diff | Foreign ID, reverse, pagination/version and browser link tests |
| Mutating operations | Existing specification/agent/sandbox/quality/recovery/delivery exact-payload approvals retained | Preserved no-bypass and real-runtime CI; review action is read-only and explicitly confirmed |
| Browser | Server-side proxy credentials; no raw HTML/images in AI Markdown; private no-store responses; bundle scan | Frontend CI and private SSE evidence |
| Runtime | Existing hardened gVisor sandbox and curated digest-pinned tools | All seven jobs, including real-runtime security, quality, recovery and delivery build CI, passed at c8bb527 |
| Local processes | Loopback-only ports, AI disabled, random API key kept in process environment; restart verifies owned processes | Tracked launcher startup/restart and real API/browser checks |

Production prerequisites remain verified OIDC configuration, suitable secret storage, managed database/backups, worker capacity, hardened Linux runtime and service-specific provider configuration. Repository source, keys, logs and local databases are not committed. Protected user files remain untracked and untouched. The protected parser test is excluded from local discovery.
