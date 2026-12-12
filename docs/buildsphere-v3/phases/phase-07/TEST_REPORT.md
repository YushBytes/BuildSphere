# Phase 7 test report

## Recorded local results

| Check | Actual result | Scope |
|---|---|---|
| Full SQLite Python run | 1,189 passed, 28 skipped, one existing AnyIO warning | Full run before the final two focused regressions were added; protected parser test excluded by existing repository configuration |
| Final focused backend run | 73 passed | X-Ray queries, workflow APIs, grounding and understanding; includes actual return-site regression |
| Project intelligence suite | 256 passed at that checkpoint | Overlaps the above; not an additional independent total |
| Frontend unit/component/integration | 131 passed in 17 files | Includes preserved shell/authentication behavior and X-Ray layout invariants |
| Final production browser regression | 64 passed, two existing skips | Desktop/mobile; new intentionally delayed empty-scene test, source selection, focused canvas, identity warning and original accessibility assertions |
| Actual A–L journeys | All twelve passed | Real frontend/backend/DB/source/graph/local-Qwen; distinct from intercepted contract fixtures |
| Final native viewport review | Six viewports passed | Actual frustum-visible data, visible identity warning, unclipped visible labels, zero horizontal overflow and zero axe violations |
| Initial unavailable WebGL / actual mobile touch | Passed | Real mobile touch protocol, keyboard source selection and source evidence without WebGL |
| Ruff / mypy / frontend lint / types / build | Passed | Strict new-code profile and 205 configured Python source files; no type suppression or accessibility-threshold reduction |

Counts overlap and must not be summed. Existing platform-dependent skips remain explicit. Actual hosted PostgreSQL/SQLite totals and all seven job outcomes are checked independently against the delivery SHA; the local full-suite checkpoint is not substituted for them.

## Hosted publication evidence

The implementation checkpoint `843c5991c2a78f93aef761b26587c8211ce1daa7` passed all seven hosted jobs in [run 49018100229](https://github.com/YushBytes/BuildSphere/actions/runs/49018100229). [Recorded job metadata](verification/implementation-ci.json) supports that exact checkpoint. Subsequent camera/identity/label corrections were locally regression-tested and committed as `d717e2cf549298c05c275138c68fdad77f750199`.

The final documentation/evidence commit has its own SHA and must receive a fresh seven-job run. The final delivery receipt/A–W report records that exact final SHA, run URL, independently read branch head and seven conclusions. This checked-in report does not claim to know its own future commit hash or future CI result. A green earlier run does not waive that gate.

## Defects discovered and corrected

- Invalid edge kinds initially passed through the trivial self-path fast path; explicit 422 validation corrected it.
- Type checks caught traversal row-variable reuse and optional iterator handling; corrected without weakening checks.
- Explicit labels corrected an ambiguous Quality selector in browser tests.
- Larger-project verification initially selected smaller snapshots by assumption; actual measured inventory selected the 2,569-node Express graph. Source search uses an actual full path beyond the first bounded page.
- The keyboard fallback test initially focused the recovery control rather than a source entity; its selector now targets entity buttons and exercises source selection.
- Manual screenshots caught empty loading bounds feeding infinity into a camera transition. Finite fallback bounds and invalid-pose guards corrected it. The new regression deliberately holds graph requests until an empty scene renders, then requires real entities inside the camera.
- Mobile captions were clipped at canvas edges; cached width-aware placement and actual label-bound checks corrected them.
- The development identity warning scrolled away and its translucent background allowed text bleed. It is now sticky, opaque and measured into header/sidebar offsets, with a resize fallback. Unit/browser checks preserve fail-closed production behavior.
- The carried FastAPI return-object case now cites the actual return line rather than only the response_model decorator.

## Verification boundaries

Contract browser fixtures are explicitly separated from real A–L journeys and source-byte validation. Controlled source fixtures are authored test data, never executed. No generated concept is treated as runtime evidence. The final sustained test and performance records distinguish CPU callback time, frame intervals, hardware/software rendering and actual resource observations. Product-owner approval remains external.
