# Dependency and license audit

No dependency was installed, upgraded or automatically fixed. `pyproject.toml` requires Python >=3.12,<3.13 and pins direct runtime/dev packages. The frontend pins versions in package.json with a package-lock. Python has no complete transitive lockfile; reproducibility and advisory coverage require future review. Installed `.venv` differs from declared tooling and lacks PyJWT/google-genai; `.venv312` has matching core pins and was only executed with bytecode disabled.

Current online npm audit (2026-12-10, authorized network check) reports {'info': 0, 'low': 0, 'moderate': 0, 'high': 0, 'critical': 0, 'total': 0} over 660 dependency entries. This is a time-specific advisory result, not a safety certification. Initial restricted-DNS npm audit failed and is not counted as clean. `pip_audit` is absent from the existing environment; no package was installed just to broaden this audit. Exact base CI's dependency job passed at its run time; current complete Python advisories remain unverified.

| Installed Python package | Version | Distribution license metadata |
|---|---|---|
| fastapi | 0.138.0 | MIT |
| uvicorn | 0.49.0 | BSD-3-Clause |
| pydantic | 2.13.4 | MIT |
| google-genai | 3.7.0 | Apache-2.0 |
| sqlalchemy | 2.0.36 | MIT |
| alembic | 1.14.0 | MIT |
| PyJWT | 2.15.1 | MIT |
| cryptography | 50.0.1 | Apache-2.0 OR BSD-3-Clause |
| httpx | 0.28.1 | BSD-3-Clause |
| httpx2 | 2.17.0 | BSD-3-Clause |
| starlette | 1.6.0 | BSD-3-Clause |
| pytest | 9.0.3 | MIT |
| ruff | 0.17.6 | MIT |
| mypy | 2.4.1 | MIT |

License metadata is preliminary evidence, not a full transitive/redistribution audit. No root project LICENSE file was found; clarify repository licensing before distributing a derivative. The locally vendored React Bits license and Manrope OFL notice must remain with reused assets. Review actual native binaries, lockfile package license fields and asset attribution in future packaging.

| Frontend direct runtime dependency | Pinned version |
|---|---|
| `@codemirror/lang-javascript` | 6.2.5 |
| `@codemirror/lang-json` | 6.0.2 |
| `@codemirror/lang-markdown` | 6.5.3 |
| `@codemirror/lang-python` | 6.2.1 |
| `@codemirror/lang-sql` | 6.10.0 |
| `@codemirror/language` | 6.13.1 |
| `@codemirror/search` | 6.7.3 |
| `@codemirror/state` | 6.7.6 |
| `@codemirror/view` | 6.44.2 |
| `@lezer/highlight` | 1.2.5 |
| `@tanstack/react-query` | 5.108.5 |
| `lucide-react` | 1.88.0 |
| `next` | 16.5.0 |
| `react` | 19.3.1 |
| `react-dom` | 19.3.1 |
| `react-markdown` | 10.1.0 |
| `server-only` | 0.0.1 |
| `three` | 0.187.0 |
| `zod` | 4.6.7 |

Potential overlap is purposeful until measured: Python HTTPX vs Starlette's installed httpx2 test transport; multiple CodeMirror language modules; custom Three versus candidate React Three Fiber; framework/native platform optional lock entries. Do not call them unused without import/bundle analysis. Build and tests succeeded on installed Windows dependencies; Linux portability evidence is exact-base CI, not a new local Linux run. Native cryptography, psycopg2 and model/speech backends need platform-wheel/runtime compatibility checks.

Paid-service dependence: real LLM selection currently needs Gemini configuration; provider-neutral abstraction should be retained while removing this mandatory dependency through local-first Phase 1 design. OIDC/Vault/GitHub App code depends on configured external services but not proof of a paid requirement. Deployment currently has no live provider. No claims about current deprecations or unverified vulnerabilities are made.

Candidate model/code license evidence is in [AI architecture](../../AI_ARCHITECTURE.md). Check exact downloaded weights and voices, not just open-weight labels; graphics assets and proprietary design references are separate licensing concerns.

## Current verification limits

Starlette test transport emitted a BlockingPortal deprecation warning; no automatic package change was made. Direct pins and successful builds are not a complete compatibility/license certificate. pip-audit remains unavailable. Current npm JSON and Python metadata are in the evidence directory; no unverified advisory is reported as a confirmed vulnerability.
