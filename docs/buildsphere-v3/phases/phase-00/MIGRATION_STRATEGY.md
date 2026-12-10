# Safe migration strategy

Base recommendation: V2 at `efc68739f46addb65833e4997012ea4c6cd9aabc`; `feature/buildsphere-v3` starts there with all main/V2 history intact. See [comparison](BRANCH_COMPARISON.md). No merges, cherry-picks, rewrites, branch deletion or implementation removal occurred. PR 3 remains separate. Main-only legacy guidance is superseded for this authorized V3 branch.

1. **Phase 0:** freeze product requirements and traceability, establish actual verification, preserve legacy and user files, commit documentation only.
2. **Phase 1 (approval required):** introduce shared context/evidence contracts, account ownership compatibility design, local provider/evaluation/resource boundaries, deterministic analysis adapters and durable jobs. No UI feature may claim these foundations before its vertical slice is demonstrated.
3. **Phase 2:** approve original cinematic concepts and shared rendering/2D/motion infrastructure with actual graph data and measured budgets.
4. **Phases 3–5:** real authentication and project library; account mapping; secure import/private authorization; exact immutable versions. Preserve internal tenant boundaries, old records and audit history.
5. **Phases 6–9:** migrate overview/understanding, exactly three X-Ray modes, functionality code exploration and one voice/text guide. Remove standalone generator/recovery user journeys only in authorized slices; never silently delete backend utilities.
6. **Phases 10–13:** enable only verified isolated previews and authorized browser/API validation; consolidate observations, hypotheses and diagnostics in Insights. No public hosting or automatic source repair.
7. **Phases 14–17:** version/finding evolution, revalidation/release assessments, full refinement, security/performance/accessibility and exact-commit verification.

Account migration must resolve existing shared-organization ambiguity before assigning ownership; no schema/data change is authorized now. Additive mappings, compatibility reads, backup/restore rehearsal and both-engine integrity checks precede cutover. Keep snapshot/file hashes stable; convert evidence with explicit provenance and producer versions. Do not relabel heuristic relationships as observed behavior.

Rollback future releases through tested data-compatible deploys and verified backups, not Git resets or deletion of new evidence. Retain old readers through a documented compatibility window. Feature flags may keep unverified previews/voice unavailable; they may not fabricate results. Stop migration on ownership loss, evidence mismatch, unsafe execution, credential leakage or unsupported model quality.

Cost/risk: substantial product transformation, not merely redesign. No person-day estimate is defensible from this audit. Primary risks are ownership migration, unified evidence semantics, local resource contention, heuristic parsing and execution security. Required owner decisions: account mapping, local-model evaluation thresholds, resource budgets, Phase 2 concepts and future V3 CI triggers. [Phase 1 recommendation](PHASE_01_PREREQUISITES.md) remains planning only.
