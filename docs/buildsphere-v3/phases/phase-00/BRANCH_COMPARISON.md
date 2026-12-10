# V1 versus V2: evidence-backed base decision

| Dimension | main / V1 | V2 |
|---|---|---|
| Exact audited SHA | `c66413a575650e04e872781b8c5165a35ada732a` | `efc68739f46addb65833e4997012ea4c6cd9aabc` |
| Ancestry | Common ancestor; 0 unique commits versus V2 | 19 additional commits; main is an ancestor |
| Current exact-commit CI | Run [47772205280](https://github.com/YushBytes/BuildSphere/actions/runs/47772205280), success | Push run [48352183295](https://github.com/YushBytes/BuildSphere/actions/runs/48352183295), all 7 jobs success; PR run [48352196892](https://github.com/YushBytes/BuildSphere/actions/runs/48352196892), success |
| Capability | Eight legacy systems and hardened platform | Same foundations plus immutable source previews, CodeMirror explorer, 3D city, comparisons, durable metered Copilot, decision journal, composed reviews, non-root web packaging |
| Debt | Legacy generator/admin product direction; external integration gaps | Same debt plus additional UI modes, organization coupling, heuristic analysis, Gemini-only real provider |
| Local retest | Not separately executed; static Git comparison and current exact-commit CI | New Phase 0 tests and real local runtime; see baseline |
| Security | OIDC and controlled sandbox architecture; external service verification still bounded | Carries controls forward; adds scoped source checks and private Copilot memory; no independent sandbox certification |

**Recommend V2 at `efc68739f46addb65833e4997012ea4c6cd9aabc`.** It contains all main history, has current exact-commit CI, and preserves relevant source/graph/context improvements. Starting on main would require selective integration of 194 changed paths (9,813 additions / 403 deletions), increasing repeated migration work. Newest alone was not the selection criterion.

`git fetch --no-tags origin` succeeded outside restricted DNS. Remote main and V2 matched local refs; no V3 branch existed remotely or locally before creation. No tags were present. Open [PR 3](https://github.com/YushBytes/BuildSphere/pull/3) proposes V2 into main and remains unmerged. V2 work is unmerged, not discarded. No automatic merge, pull or deletion occurred.

V3 was safely created as `feature/buildsphere-v3` from V2 after checking the untracked-only tree. No tracked local changes existed; a second worktree was unnecessary. Original user paths remain untracked and untouched. The existing main-only CONTRIBUTING/ADR guidance is historical: the explicit V3 user instruction overrides it for this task.

Migration cost is **substantial, qualitative and unestimated in days**: account ownership and evidence foundations first; replace product navigation and visual language; add missing validation/voice/preview capabilities. Existing V2 additions remain available on their branch and in V3 ancestry. Conflicts will concentrate in shared context, navigation, provider selection and ownership. Roll back future migrations through tested compatibility procedures, not history rewriting.
