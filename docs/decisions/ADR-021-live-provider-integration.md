# ADR-021: Live repository and deployment providers behind least-privilege contracts

- Status: Accepted (Phase 12). The GitHub App adapter is implemented and tested with a recording transport; **no live
  repository write or deployment has been performed by this project.**

## Repository provider

- The existing `RepositoryProvider` contract is unchanged:
  - reads, blobs, trees and commits;
  - fast-forward-only branch updates with the expected head;
  - no force push, no history rewrite.
- All Phase 9 safeguards remain:
  - exact revision checks and change-set hash approval;
  - Quality Guardian gate and recovery verification;
  - repository and branch allowlists;
  - no default-branch writes unless policy allows them.
- New credential path: **GitHub App** installation tokens (`github-app:<installation id>`), minted per operation for
  ONE repository with ONLY `contents: write` and `metadata: read`.
  - The App JWT is RS256, `iat` 60 s in the past, with at most 9 minutes of validity.
  - A grant broader than requested is refused and revoked immediately; `revoke()` deletes a token early.
- The App private key comes from the secret store and is never stored by BuildSphere.

## Deployment provider

- The contract (`validate_target`, `submit(idempotency_key, artifact, artifact_sha256, ...)`, `status`, `health`,
  `rollback`) is exercised by a contract suite: idempotent submit and rollback, artifact hash enforcement, and no
  secrets in status details.
- Production deployment still requires an approved release, an explicit exact-hash plan approval for production, a
  verified artifact, environment allowlists, health checks and recorded outcomes.
- **No live deployment adapter exists.** Readiness reports it as BLOCKED. A fake provider is never reported as live.

## Consequences

Enabling live writes means installing a GitHub App on the target repositories and putting its key into the secret
store. A live deployment platform needs an adapter written against the contract and verified against that platform.
