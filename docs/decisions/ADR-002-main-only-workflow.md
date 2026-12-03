# ADR-002: Develop directly on `main`

- **Status:** Accepted (2026-12-03)
- **Context:** Earlier work used phase branches and pull requests (`phase-1-platform-foundation`, `phase-1-boom-integration`, `phase-2-boom-engine`; PRs #1 and #2). The project owner decided to simplify to a single branch.

## Decision

- All development happens on `main`. No feature branches, no new pull requests.
- Every commit to `main` must leave the repository working: the full test suite and quality gates pass locally before pushing (`CONTRIBUTING.md`).
- History is never rewritten: no force-push, no rebase of published commits, no squashing of existing history.
- The historical branches are kept for reference. PRs #1 and #2 were integrated by fast-forward (`ba22216..16c797e`) and are recorded as merged on GitHub.

## Consequences

- There is no review gate before code reaches `main`; CI runs after the push. Local verification is the gate, so commits stay small and coherent (Conventional Commits).
- A broken push is fixed forward with a new commit, never by rewriting history.
