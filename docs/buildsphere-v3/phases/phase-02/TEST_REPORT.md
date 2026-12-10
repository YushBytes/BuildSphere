# Test report

Tests cover scene scope rejection, malformed and dangling data, direction, provenance, deterministic layout and profile limits. Local build, mounted-browser scenarios and hosted workflow status are recorded below when completed. The protected parser test is excluded from the selected backend regression.

| Check | Outcome |
|---|---|
| `npm.cmd test` | 97 passed |
| `npm.cmd run lint` | Passed |
| `npm.cmd run build` | Next.js production build and TypeScript passed |
| `npm.cmd run scan:bundle` | 78 JavaScript assets scanned |
| `python -B -m pytest -q tests/project_intel --ignore=tests/test_parser.py -o cache_dir=outputs/phase02/pytest-cache` | 143 passed |
| Playwright desktop and mobile WebGL fallback | 2 passed in local Edge |
| Production Next.js with disposable API/worker and existing local inference | Browser exit 0. Real archive, snapshot switching, scene controls, three profiles, static and local AI evidence, cancellation, keyboard citation, mobile, and forced WebGL failure and recovery passed. |
| Controlled larger scene | 185 entities and 184 edges. Profile caps and timing verified. |

The local production build used the tested working changes that became the Observatory implementation commit. The hosted result is an external exact-commit receipt because adding that result to the same tree would change the commit SHA. [Branch workflow runs](https://github.com/YushBytes/BuildSphere/actions?query=branch%3Afeature%2Fbuildsphere-v3) Â· [Browser results](browser-verification.json)

The protected local environment check matched all 10,985 `.venv312` files. The parser test, protected worktree files, frozen corpus and CI workflow were left intact. Main and V2 branch verification is included in the external publication receipt.


## Refinement review

The [refinement record](refinement/REVIEW.md) contains current screenshots, matched-workload measurements, browser results and outstanding acceptance work.


## Final visual transformation

See the [closure implementation report](closure/IMPLEMENTATION_REPORT.md), [15 runtime criteria](closure/VISUAL_ACCEPTANCE.md), [measurements and 15-minute exercise](closure/PERFORMANCE_REPORT.md), and [final screenshots and walkthrough](closure/SCREENSHOT_INDEX.md). Owner visual approval remains pending.
