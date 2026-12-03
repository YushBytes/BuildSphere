# ADR-009: Immutable hashed specification snapshots with version-bound human approval

- **Status:** Accepted (2026-12-03). It refines ADR-005.
- **Context:** Phase 2.5 found that `ready_for_planning` could be trusted blindly, approvals were not bound to content, and stale inputs could reach planning. MVP Track 1 ("Engineering Brief You Can Trust") requires that a person approves exactly what Boom plans from.

## Decision

- **Canonical hashing** (`src/intelligence/contracts/canonical.py`, identifier `bs-json-c14n/1`): Unicode NFC, sorted keys, compact separators, no NaN, UTF-8, then SHA-256. Each snapshot records the canonicalization it used.
- **Snapshots:**
  - `specification` artifacts are immutable;
  - each records `based_on` (idea revision, clarification revision and every artifact version) and `content_sha256`;
  - `snapshot_is_current()` compares those against the project's present state.
- **Approval** (`intelligence_specification_approvals`, unique per snapshot):
  - only an organization owner or admin may decide;
  - the request must echo the reviewed `content_sha256`;
  - approval requires the snapshot to be intact, ready for planning and still current;
  - repeating the same decision is idempotent; a different one is a conflict.
- **Boom never trusts the snapshot's own claims.** `accept_snapshot()` re-verifies:
  - existence for the project and version;
  - canonicalization and hash;
  - contract name and major version;
  - project and organization;
  - content readiness (`contracts.readiness.check_specification`);
  - an approval bound to this snapshot id and hash;
  - currency.
- **Planning re-validates at execution, not only at creation.** `POST /planning-runs` calls `accept_snapshot` and binds the run to `(snapshot id, version, sha256)`. The planning task calls it again and refuses if the hash differs (`SPEC_HASH_CHANGED`) or the project changed in between (`SPEC_STALE_SNAPSHOT`).
- **The workflow gate never approves by itself:**
  - it is skipped when the snapshot is not ready;
  - it passes only for an existing approval bound to the snapshot;
  - otherwise it waits.
  `POST /intelligence/brief-runs/{run}/approval` records the decision through Intelligence, then resolves the gate. A rejection fails the run.
- **Provenance is lexical evidence, not entailment.**
  - An `explicit` claim needs a verbatim quote (at least 2 content words, with overlap) from one user-authored value.
  - Unsupported quotes are relabeled `inferred` (`quote_unsupported`), and user edits are `user_asserted`.
  - This is documented as verification that the words appear, not that the claim is correct.

## Consequences

- Any change to the idea, the clarifications or an artifact invalidates approvals for older snapshots. Users must create, review and approve a new snapshot. This is deliberate.
- Planning is reproducible: the same approved snapshot always yields byte-identical plan content (`plan_sha256`).
