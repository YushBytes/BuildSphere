# Phase 3 test report

Local environment: Windows, Python3.12 existing .venv312, installed Node/Next16 and native Microsoft Edge via Playwright. No environment mutation or model download was required. Existing local Qwen was used only in the authorized private test journey.

| Check | Observed result |
|---|---|
| npm run lint | PASS |
| npm run typecheck | PASS |
| npm test | 106 passed |
| npm run build | PASS production build |
| npm run scan:bundle | PASS90 client assets, no detected server secrets |
| python -B -m pytest tests/security tests/test_identity.py tests/project_intel | 233 passed before two added broker-hint parameters; no failures/skips, one upstream Starlette deprecation warning |
| python -B -m pytest tests/security/test_phase3_entry.py tests/security/test_oidc_authentication.py | Final focused36 passed, no failures/skips, same upstream warning |
| Repository ruff; strict auth/test ruff; auth/config mypy | PASS |
| Focused desktop/mobile sign-in accessibility and motion | 4 passed; both themes, full contrast assertions retained |
| Final local browser harness | See evidence/browser.json; no captured page errors; signed provider, genuine backend/session, existing local Qwen |
| Local Docker/Compose | BLOCKED daemon unavailable; no fabricated local result |
| Hosted CI all seven jobs | Required against exact published SHA; final run/receipt is reported after publication |

Browser A: landing/navigation, real Three.js public sample and private401. B: invalid source URL, registration, signed new identity, profile onboarding and immediate existing home. C: returning identity, reload restoration, protected project and logout401. D: cross-account403, forged onboarding422, foreign-origin403; complementary automated callback/redirect/configuration regressions. E: authorized source evidence, Observatory and actual existing local Qwen with citations. F: six landing/authentication viewport captures, mobile navigation, keyboard provider entry, reduced-motion and unavailable-WebGL list fallback. Registration invalid provider/passwordless codes require the real external provider and remain blocked.

The isolated RS256 issuer is test infrastructure adapted from the existing authentication tests. It does not implement product fake authentication and is not shipped into the application. Production identity validation, PKCE and ownership enforcement run unchanged against it. Deterministic signed-provider tests cannot verify Auth0 configuration, real social consent, email receipt or recovery delivery.

Protected tests/test_parser.py was not executed or modified. Protected web/AGENTS.md and .taste-skill were not staged. Existing assertions, dependency lockfiles and workflow security thresholds were preserved.

## Final boundary correction

Final review identified that a valid 200-character profile name plus the generated namespace suffix could exceed Organization.name on PostgreSQL. The namespace label is bounded to its existing 200-character column while preserving the full profile name. The registration/idempotence regression now runs with both a short name and the maximum-length name, checks profile preservation, and verifies the persisted namespace fits. Exact-commit hosted PostgreSQL and SQLite verification is required after this correction. Browser evidence remains applicable because this backend-only boundary correction changes no rendered interface or normal-name journey.
