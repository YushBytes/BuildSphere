# ADR-004: Intelligence artifacts as immutable, versioned, validated JSON documents

- **Status:** Accepted (2026-12-03)
- **Context:** Intelligence produces several large, nested, evolving documents (requirement sets, SRS, feasibility, technology stack, architecture, specification snapshots). They need version history, traceability to their inputs, and strict validation. Clarification questions change state individually and their answers need history.

## Decision

- **Attach Intelligence to existing platform projects.** There is no separate "IntelligenceProject"; tenancy and authorization come from `platform_projects` → organization membership.
- **`intelligence_artifacts`:** one immutable row per (project, kind, version). The content is the JSON produced by the corresponding Pydantic contract. Each row also stores:
  - `schema_version`;
  - `idea_revision`;
  - `based_on` (the versions of the artifacts it was derived from, e.g. `{"requirements": 3, "technology": 2}`);
  - `content_sha256`;
  - `generated_by` (`llm` | `user` | `system`);
  - `meta` (provider, model, token usage, attempts, warnings — never prompts or raw output).
  A new version never mutates an old one.
- **`intelligence_idea_revisions`:** immutable revisions of the user's original input. Resubmitting identical content does not create a revision.
- **`intelligence_clarification_questions` / `_answers`:** relational rows, because questions are answered and dismissed individually and answers keep full history.
- Kind and status columns are strings validated by the contracts, **not database enums**. This avoids the enum name/value mismatch found in Phase 1 and lets the contract evolve without migrations.
- Requirement-level relational rows were rejected for now: requirements are always produced, edited and versioned as a coherent set, and cross-references are validated inside the set.

## Consequences

- Staleness is computable: an artifact whose `based_on.requirements` differs from the current requirements version is stale, and the specification validator blocks planning on it.
- Querying inside documents (e.g. "all projects with requirement X") would need JSON queries. That isn't a current requirement.
- Retention and size: artifacts are bounded by contract field limits. Pruning old versions is not implemented.
