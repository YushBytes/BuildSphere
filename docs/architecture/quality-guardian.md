# Quality Guardian (Phase 7)

Independent, evidence-driven verification of a software project. A task is not successful because an agent says so; it is successful only when verification produces sufficient evidence. Decision record: [ADR-016](../decisions/ADR-016-quality-guardian.md). API: [`quality-guardian-api.md`](../api/quality-guardian-api.md). Security: [`QUALITY_GUARDIAN_SECURITY.md`](../security/QUALITY_GUARDIAN_SECURITY.md).

## Components

| Module | Responsibility |
|---|---|
| `src/quality/contracts.py` | Statuses, severities, confidence, evidence kinds, finding/check builders, run request |
| `src/quality/profiles.py` | Check catalog, versioned profiles, gate rules, project overrides |
| `src/quality/source.py` | Frozen verification workspace; `SourceView` (re-verified blobs, classification, secret-bearing files listed, never read) |
| `src/quality/planning.py` | Applicability, ecosystem/framework detection, exact sandbox requests, `plan_sha256` |
| `src/quality/harness.py` | Versioned in-sandbox harnesses and their command encoding |
| `src/quality/results.py` | Sandbox evidence → check results (JUnit XML, harness JSON, ruff JSON, mypy text, Alembic steps) |
| `src/quality/secrets.py`, `sast.py`, `vulns.py` + `versions.py`, `api_contract.py`, `migrations.py`, `architecture_policy.py`, `accessibility.py`, `performance.py` | Static checks |
| `src/quality/gates.py` | Deterministic gate and secondary score; waiver policy |
| `src/quality/report.py`, `history.py` | JSON/Markdown reports; comparison, resolution and flaky signals |
| `src/quality/models.py` | Eight tables (migration `b9c0d1e2f3a4`) |
| `src/workflows/quality.py` | Boom workflow, handlers, wake-up hook, reconcile |
| `src/workflows/quality_api.py`, `quality_tools.py` | API; read-only agent tools |

## Workflow `quality_verification@1`

```mermaid
flowchart LR
  init --> plan --> approval{{approval gate}}
  approval --> build & tests & lint & migrations
  plan --> dependencies & secrets & sast & api_contract & architecture & accessibility
  build & tests --> performance
  build & tests & lint & migrations & dependencies & secrets & sast & api_contract & architecture & accessibility & performance --> evidence --> gate --> report --> cleanup
```

- **init**: re-verifies the frozen input (revision hash, every blob) and records the verified input manifest as an artifact (Phase 8 rebuilds recovery baselines from it). Failure blocks the run (`BLOCKED` gate decision recorded).
- **plan**: detects ecosystems/frameworks, decides each check's status, builds exact sandbox requests and `plan_sha256`, records approval reasons (from the sandbox approval policy), and records the static migration graph check.
- **approval** (gate): passes when no execution needs approval or the approved hash equals the plan hash; otherwise waits for an owner/admin (no worker held). A run created by the Recovery Engine carries an *approval delegation* from the human recovery approval; the plan is pre-approved only if its revision, profile and every harness hash match it (`approval_source` records it).
- **build / tests / lint / migrations** (execution families): submit Assembly Sandbox jobs (`sandbox_execution@1`, idempotency key `quality:<run>:<check>`), suspend until they settle, then parse the evidence. A run-finished hook wakes them after the sandbox run's commit.
- **static families**: analyze the frozen input in the task.
- **performance**: durations/limits/OOM of this run's jobs plus static asset sizes.
- **evidence**: finding lifecycle states, resource accounting, flaky signals; anything still pending becomes `incomplete` (`NOT_EXECUTED`).
- **gate**, **report**, **cleanup** (verifies jobs finished and cleaned; retires the verification workspace).

Check failures are data, not task failures. Every write is fenced (run lock + fencing token). Retries are idempotent (checks already recorded are not rewritten; child jobs are deduplicated by idempotency key).

## Profiles

| Profile | Checks (required in bold) | Blocking rules |
|---|---|---|
| `quick@1` | **build, format, lint, secrets**, sast, tests | secrets ≥ high; security ≥ critical |
| `standard@1` | **build, tests, lint, format, typecheck, dependency_vulnerabilities, secrets, sast, architecture** | + dependencies (scanner results) ≥ high; architecture policy violations ≥ medium |
| `comprehensive@1` | standard + **api_contract, migrations_static, migrations_runtime**, accessibility, performance | security ≥ high with high confidence; dependencies ≥ medium; API/migration policy violations ≥ high |

A project override (`PUT /quality/policies/profile_override`, admin, versioned) may add or (un)require checks, add gate rules and change sandbox limits. The resolved document is stored on every run.

## Checks and supported ecosystems

| Check | Where | Supported | Otherwise |
|---|---|---|---|
| build | sandbox | Python: byte-compilation of every `.py` file (syntax/build validation). PEP 517 packaging builds are not run (need registry access) | Other ecosystems detected by manifest → `not_supported`; mixed repos → `incomplete` (`PARTIAL_COVERAGE`) |
| tests | sandbox | pytest (tool image; JUnit XML) when configured/used, else unittest (base image; harness JSON) | No test files → `incomplete` (`NO_TESTS_FOUND`) |
| lint / format | sandbox | ruff check (JSON) / ruff format `--check` (tool image) | Tool missing → `not_supported` (`TOOL_UNAVAILABLE`) |
| typecheck | sandbox | mypy with the project's configuration (tool image) | as above |
| migrations_runtime | sandbox | Alembic: upgrade head → downgrade base → upgrade head, then `alembic check` drift, on a **disposable SQLite database created inside the sandbox** | Non-Alembic → `not_supported`; PostgreSQL/MySQL disposable databases deferred |
| migrations_static | static | Alembic (incl. merge revisions), Django graphs, Flyway version numbering | Prisma/Rails/Liquibase detected → `not_supported` |
| dependency_vulnerabilities | static | Exact versions from requirements pins, poetry/uv/pdm/Pipfile locks, package-lock v1–v3 (transitive), Cargo.lock, go.mod, pom/csproj exact versions; PEP 440, SemVer and numeric version ordering | yarn/pnpm/gradle/packages.lock: listed, unparsed → `incomplete` |
| secrets | static | Provider formats (high confidence) and generic assignments (medium); secret-bearing files listed without reading | — |
| sast | static | Python AST rules (static indicators); JS/TS and configuration pattern rules (heuristics) | Other languages: not analyzed |
| api_contract | static | Route inventory (Phase 5), duplicates, unresolved schema names, OpenAPI JSON structure/`$ref`/operationIds, code↔spec consistency, baseline breaking changes | YAML OpenAPI listed, not validated |
| architecture | static | Policy rules `layers`, `forbidden_import`, `no_cycles`, `forbidden_call`, `allowed_external` | Invalid policy → `error` |
| accessibility | static | HTML parser checks; JSX/TSX/Vue patterns | No browser runtime |
| performance | static + run data | Durations, limits, OOM, large assets | Benchmarks `not_supported` |

## Evidence model

- **Run** (`quality_runs`): input identity, resolved profile, plan and its hash, approval binding, environment (backend, runtime profile, image digests, advisory database status), resources.
- **Check** (`quality_checks`): status, reason code, tool name/version, metrics, details (plan entry, sandbox job id, spec hash, image, harness label/sha256, parsed results), evidence ids.
- **Finding** (`quality_findings`): fingerprint, check, rule and rule version, category, severity, confidence, kind (`tool_result`, `scanner_result`, `static_indicator`, `heuristic`, `policy_violation`, `recommendation`), state, path, line range, recommendation, evidence, evidence ids, revision, first/last seen.
- **Evidence** (`quality_evidence`): sandbox logs, outputs and result archives, per-check analysis outputs and reports, each with its artifact id and sha256.
- **Gate decisions** (`quality_gate_decisions`): every decision (automatic, re-evaluation, rejection) with reasons, blocking findings and the score.

## Reports

`GET /runs/{id}/report?format=json|markdown`. Sections: executive summary, evaluated input, profile, environment, one section per check family, gate decision, incomplete/unsupported checks, classification (verified facts / static indicators / inferences / missing evidence / unsupported), findings, evidence references, reproduction (plan hash, job spec hashes, images), limitations. Reports are artifacts; re-evaluation produces new ones.

## Limitations

- Python is the only ecosystem with execution checks. The tool image must be built and configured by digest; without it, tests (pytest), lint, format, typecheck and runtime migrations are `not_supported`.
- Tests that import third-party packages fail to collect in the sandbox unless the curated image contains them; this is reported as `error` (`DEPENDENCIES_UNAVAILABLE`), never as a test failure or pass.
- Static indicators and heuristics are not confirmed vulnerabilities; no complete security, accessibility or performance claim is made.
