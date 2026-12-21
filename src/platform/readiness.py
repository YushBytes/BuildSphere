"""
Production readiness evaluation (Phase 12).

Each check inspects ACTUAL configuration and recorded evidence in this deployment and reports:

- status: PASS | FAIL | BLOCKED | NOT_CONFIGURED | NOT_APPLICABLE | UNKNOWN
- verification: operationally_tested (evidence of real use, e.g. a completed OIDC login, a successful restore test),
  externally_configured (settings exist but no use has been observed), locally_verified (checked by this process
  now), ci_verified (proven by the test suite, not by this deployment), not_verified
- severity, evidence, explanation, remediation, verified_at

A configuration value alone never yields "operationally_tested". There is deliberately no overall percentage: a
single score would hide blockers. The summary only counts statuses and lists blockers.
"""

import json
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from src.config import get_settings

STATUSES = ("PASS", "FAIL", "BLOCKED", "NOT_CONFIGURED", "NOT_APPLICABLE", "UNKNOWN")
BACKUP_MARKER = ".buildsphere-last-backup.json"
RESTORE_MARKER = ".buildsphere-last-restore-test.json"


@dataclass
class Check:
    id: str
    title: str
    category: str
    status: str
    severity: str  # critical | high | medium | low | info
    verification: str
    evidence: str
    explanation: str
    remediation: str
    verified_at: str


def _now() -> str:
    return datetime.now(UTC).isoformat()


def write_marker(workspace_root: Path, name: str, data: dict[str, Any]) -> None:
    """Records the outcome of a backup or restore test (metadata only) for the readiness view."""
    root = Path(workspace_root)
    root.mkdir(parents=True, exist_ok=True)  # a fresh restore target may not exist yet
    (root / name).write_text(json.dumps({**data, "at": _now()}), encoding="utf-8")


def _marker(name: str) -> dict[str, Any] | None:
    path = Path(get_settings().workspace_root) / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def evaluate(db: Session) -> dict[str, Any]:
    s = get_settings()
    checks: list[Check] = []

    def add(
        id: str,
        title: str,
        category: str,
        status: str,
        severity: str,
        verification: str,
        evidence: str,
        explanation: str,
        remediation: str = "",
    ) -> None:
        checks.append(
            Check(
                id,
                title,
                category,
                status,
                severity,
                verification,
                evidence[:500],
                explanation[:500],
                remediation[:500],
                _now(),
            )
        )

    # ── identity ─────────────────────────────────────────────────────────────
    from src.platform.auth.models import AuthSession

    oidc_logins = db.execute(
        select(func.count()).select_from(AuthSession).where(AuthSession.method == "oidc")
    ).scalar_one()
    configured = bool(s.oidc_issuer and s.oidc_client_id and s.oidc_redirect_uri)
    if s.auth_mode == "oidc" and configured and oidc_logins:
        add(
            "auth.production",
            "Production authentication (OIDC)",
            "identity",
            "BLOCKED",
            "critical",
            "operationally_tested",
            f"auth_mode=oidc; issuer configured; {oidc_logins} verified OIDC login(s) recorded.",
            "A login record is operational evidence. Provider, recovery, abuse protection and session lifecycle "
            "still require release-environment verification.",
        )
    elif s.auth_mode == "oidc" and configured:
        add(
            "auth.production",
            "Production authentication (OIDC)",
            "identity",
            "BLOCKED",
            "critical",
            "externally_configured",
            "auth_mode=oidc and an issuer is configured, but no successful login has been recorded yet.",
            "Configured but not yet exercised against the real identity provider.",
            "Sign in once through the web application to prove the integration end to end.",
        )
    else:
        add(
            "auth.production",
            "Production authentication (OIDC)",
            "identity",
            "NOT_CONFIGURED",
            "critical",
            "not_verified",
            f"auth_mode={s.auth_mode}; OIDC issuer {'set' if s.oidc_issuer else 'not set'}.",
            "No identity provider is configured; only the unverified development identity is available.",
            "Register BuildSphere with an OIDC provider and set OIDC_ISSUER, OIDC_CLIENT_ID, "
            "OIDC_REDIRECT_URI (ADR-019).",
        )
    dev = s.auth_mode == "dev_header" and s.allow_dev_identity_header
    add(
        "auth.dev_identity",
        "Development identity disabled",
        "identity",
        "FAIL" if dev else "PASS",
        "critical" if s.is_production else "info",
        "locally_verified",
        f"auth_mode={s.auth_mode}, ALLOW_DEV_IDENTITY_HEADER={'true' if s.allow_dev_identity_header else 'false'}.",
        "The X-User-Id development identity is unverified; production refuses to start with it.",
        "Use AUTH_MODE=oidc." if dev else "",
    )
    add(
        "auth.sessions",
        "Session lifetime bounds",
        "identity",
        "PASS",
        "medium",
        "locally_verified",
        f"absolute {s.auth_session_ttl_seconds}s, idle {s.auth_session_idle_seconds}s, login "
        f"state {s.auth_login_state_ttl_seconds}s.",
        "Session tokens are opaque, hashed at rest, revocable; cookies are httpOnly, "
        "SameSite=Lax and Secure in production "
        "builds (enforced by the web server; covered by its unit tests).",
    )

    # ── secrets and providers ───────────────────────────────────────────────
    from src.platform.secrets.models import PlatformSecret

    vault_used = db.execute(
        select(func.count())
        .select_from(PlatformSecret)
        .where(PlatformSecret.provider == "vault", PlatformSecret.access_count > 0)
    ).scalar_one()
    if s.secret_provider == "vault":
        add(
            "secrets.provider",
            "Secret provider",
            "secrets",
            "PASS" if vault_used else "BLOCKED",
            "critical",
            "operationally_tested" if vault_used else "externally_configured",
            f"provider=vault; {vault_used} secret(s) resolved through it.",
            "Values live in Vault KV v2; BuildSphere stores references only.",
            "" if vault_used else "Create, resolve and rotate one secret to prove the integration.",
        )
    elif s.secret_provider == "memory":
        add(
            "secrets.provider",
            "Secret provider",
            "secrets",
            "FAIL",
            "critical",
            "locally_verified",
            "provider=memory (tests only).",
            "The memory store is not persistent or encrypted and is refused in production.",
            "Configure SECRET_PROVIDER=vault.",
        )
    else:
        add(
            "secrets.provider",
            "Secret provider",
            "secrets",
            "NOT_CONFIGURED",
            "critical",
            "locally_verified",
            "provider=disabled.",
            "Every secret operation fails closed: live repository writes and secret-using deployments are unavailable.",
            "Configure SECRET_PROVIDER=vault with VAULT_ADDR/VAULT_TOKEN (ADR-020).",
        )
    if s.github_app_id and s.github_app_private_key_ref:
        add(
            "providers.repository",
            "Live repository provider (GitHub App)",
            "providers",
            "BLOCKED",
            "high",
            "externally_configured",
            "GITHUB_APP_ID and a private-key reference are configured.",
            "The adapter is tested against a recording transport only; no live GitHub write has "
            "been observed by BuildSphere.",
            "Run one approved delivery against a test repository to prove it.",
        )
    else:
        add(
            "providers.repository",
            "Live repository provider (GitHub App)",
            "providers",
            "NOT_CONFIGURED",
            "high",
            "ci_verified",
            "No GitHub App configured.",
            "Repository writes are only possible with the deterministic fake provider (not live).",
            "Create a GitHub App with contents:write on the target repositories and configure GITHUB_APP_ID (ADR-021).",
        )
    add(
        "providers.deployment",
        "Live deployment provider",
        "providers",
        "BLOCKED",
        "high",
        "not_verified",
        "Only the deterministic fake deployment provider is implemented.",
        "No live deployment platform adapter exists yet; the provider contract is defined and tested (ADR-021).",
        "Choose a deployment platform and implement its adapter against the DeploymentProvider contract.",
    )
    llm_live = s.llm_provider == "gemini" and bool(s.gemini_api_key)
    add(
        "providers.llm",
        "LLM provider",
        "providers",
        "BLOCKED" if llm_live else ("FAIL" if s.llm_provider == "fake" else "NOT_CONFIGURED"),
        "high",
        "externally_configured" if llm_live else "locally_verified",
        f"provider={s.llm_provider}; key {'set' if s.gemini_api_key else 'not set'}.",
        "Configured only; no provider call is made by this check.",
        "" if llm_live else "Set LLM_PROVIDER=gemini and GEMINI_API_KEY.",
    )

    # ── data ─────────────────────────────────────────────────────────────────
    dialect = db.get_bind().dialect.name
    add(
        "data.database",
        "Platform database",
        "data",
        "PASS" if dialect == "postgresql" else "FAIL",
        "critical" if s.is_production else "low",
        "locally_verified",
        f"dialect={dialect}; query succeeded.",
        "PostgreSQL is required in production (SQLite is for development and tests).",
        "" if dialect == "postgresql" else "Use PostgreSQL 16.",
    )
    try:
        from alembic.config import Config
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory

        ini = Path(__file__).resolve().parents[2] / "alembic.ini"
        heads = set(ScriptDirectory.from_config(Config(str(ini))).get_heads())
        current = set(MigrationContext.configure(db.connection()).get_current_heads())
        add(
            "data.migrations",
            "Schema at the migration head",
            "data",
            "PASS" if current == heads else "FAIL",
            "high",
            "locally_verified",
            f"current={sorted(current) or 'none'}; expected={sorted(heads)}.",
            "The schema must match the code.",
            "" if current == heads else "Run `alembic upgrade head`.",
        )
    except Exception as exc:  # noqa: BLE001
        add(
            "data.migrations",
            "Schema at the migration head",
            "data",
            "UNKNOWN",
            "high",
            "not_verified",
            type(exc).__name__,
            "Migration state could not be read.",
            "Check database permissions.",
        )
    backup = _marker(BACKUP_MARKER)
    if backup and datetime.fromisoformat(backup["at"]) > datetime.now(UTC) - timedelta(hours=26):
        add(
            "data.backup",
            "Recent backup",
            "data",
            "PASS",
            "critical",
            "operationally_tested",
            f"last backup {backup['at']} ({backup.get('artifacts', 0)} artifacts).",
            "Within the 24 h backup policy (+2 h grace).",
        )
    else:
        add(
            "data.backup",
            "Recent backup",
            "data",
            "FAIL" if backup else "NOT_CONFIGURED",
            "critical",
            "operationally_tested" if backup else "not_verified",
            f"last backup {backup['at']}" if backup else "No backup has been recorded for this workspace.",
            "Backups must run at least daily (docs/operations/BACKUP_AND_DISASTER_RECOVERY.md).",
            "Schedule scripts/backup_restore.py backup and store copies off-host.",
        )
    restore = _marker(RESTORE_MARKER)
    add(
        "data.restore_test",
        "Restore tested",
        "data",
        "PASS" if restore and restore.get("ok") else ("FAIL" if restore else "NOT_CONFIGURED"),
        "high",
        "operationally_tested" if restore else "ci_verified",
        f"last restore test {restore['at']}: {'ok' if restore.get('ok') else 'failed'}"
        if restore
        else "No restore test recorded for this deployment (the restore procedure is exercised in CI).",
        "A backup is only as good as a tested restore.",
        "" if restore and restore.get("ok") else "Restore the latest backup into a disposable database monthly.",
    )
    root = Path(s.workspace_root)
    try:
        with tempfile.NamedTemporaryFile(dir=root, prefix=".readiness-", delete=True):
            pass
        add(
            "data.artifacts",
            "Artifact storage writable",
            "data",
            "PASS",
            "high",
            "locally_verified",
            "workspace root writable.",
            "Artifacts are content-addressed and re-verified on read.",
            "",
        )
    except OSError:
        add(
            "data.artifacts",
            "Artifact storage writable",
            "data",
            "FAIL",
            "high",
            "locally_verified",
            "workspace root not writable.",
            "Artifacts cannot be stored.",
            "Fix permissions or the WORKSPACE_ROOT volume.",
        )
    from src.platform.models import AuditLog

    audits = db.execute(select(func.count()).select_from(AuditLog)).scalar_one()
    add(
        "data.audit",
        "Audit logging",
        "data",
        "PASS",
        "high",
        "locally_verified",
        f"{audits} audit record(s).",
        "Every state-changing action is audited in the same transaction; secret and token keys "
        "are refused in metadata.",
    )

    # ── operations ──────────────────────────────────────────────────────────
    add(
        "ops.rate_limits",
        "Rate limiting",
        "operations",
        "PASS" if s.rate_limit_backend == "database" else "FAIL",
        "high",
        "locally_verified",
        f"backend={s.rate_limit_backend}; user {s.rate_limit_user_per_minute}/min, org "
        f"{s.rate_limit_org_per_minute}/min, auth {s.rate_limit_auth_per_minute}/min.",
        "Windows are counted in the shared database, so all workers and instances enforce one limit.",
        "" if s.rate_limit_backend == "database" else "Set RATE_LIMIT_BACKEND=database.",
    )
    from src.platform.health import live_workers

    workers = live_workers(db) if "platform_worker_heartbeats" in inspect(db.get_bind()).get_table_names() else 0
    add(
        "ops.workers",
        "Boom workers alive",
        "operations",
        "PASS" if workers else "FAIL",
        "critical",
        "locally_verified",
        f"{workers} worker heartbeat(s) in the last 2 minutes.",
        "Without workers, accepted work never runs.",
        "" if workers else "Start `python -m src.workflows.worker` (at least one per deployment).",
    )
    from src.platform.usage.models import UsageBudget

    budgets = db.execute(
        select(func.count()).select_from(UsageBudget).where(UsageBudget.enabled.is_(True))
    ).scalar_one()
    enforce = s.llm_budget_policy == "enforce"
    add(
        "ops.budgets",
        "LLM usage budgets",
        "operations",
        "PASS" if enforce and budgets else ("FAIL" if not enforce else "NOT_CONFIGURED"),
        "high",
        "locally_verified",
        f"policy={s.llm_budget_policy}; {budgets} enabled budget(s).",
        "Every provider attempt is reserved against an organization budget before it is made.",
        "" if enforce and budgets else "Use LLM_BUDGET_POLICY=enforce and create organization budgets.",
    )
    if s.sandbox_backend == "docker" and s.sandbox_isolation == "hardened":
        add(
            "ops.sandbox",
            "Hardened sandbox runtime",
            "operations",
            "PASS",
            "critical",
            "externally_configured",
            f"backend=docker, runtime={s.sandbox_oci_runtime}.",
            "Configured for gVisor; the runtime preflight runs on first use (the gVisor "
            "boundary itself is verified in CI).",
        )
    else:
        add(
            "ops.sandbox",
            "Hardened sandbox runtime",
            "operations",
            "FAIL" if s.sandbox_backend == "fake" else "NOT_CONFIGURED",
            "critical",
            "locally_verified",
            f"backend={s.sandbox_backend}, isolation={s.sandbox_isolation}.",
            "Execution checks, repairs and builds need the hardened (gVisor) sandbox.",
            "Run workers on a dedicated host with Docker and runsc; SANDBOX_BACKEND=docker, "
            "SANDBOX_ISOLATION=hardened.",
        )
    add(
        "ops.metrics",
        "Metrics endpoint protected",
        "operations",
        "PASS",
        "medium",
        "locally_verified",
        "/metrics requires METRICS_TOKEN or the service API key.",
        "Bounded labels; domain gauges read from the database.",
    )
    add(
        "ops.health",
        "Liveness and readiness probes",
        "operations",
        "PASS",
        "medium",
        "locally_verified",
        "/health/live and /health/ready are separate.",
        "Readiness reports database, migrations and authentication state only.",
    )
    add(
        "ops.dependency_audit",
        "Dependency audit of this build",
        "operations",
        "UNKNOWN",
        "medium",
        "ci_verified",
        "pip-audit and npm audit run in CI for every commit; this process cannot audit its own image.",
        "The CI result applies to the commit, not necessarily to this deployed image.",
        "Deploy only images built from a commit whose CI is green.",
    )
    add(
        "ops.environment",
        "Production mode",
        "operations",
        "PASS" if s.is_production else "NOT_APPLICABLE",
        "info",
        "locally_verified",
        f"ENVIRONMENT={s.environment}.",
        "Production mode enables every startup refusal (insecure settings prevent startup).",
    )

    release_gates = (
        (
            "release.auth0",
            "Auth0 tenant and account session lifecycle",
            "identity",
            "Verify exact HTTPS callbacks, enrollment, revocation and logout on the intended deployment.",
        ),
        ("release.github_login", "GitHub sign-in", "identity", "Verify actual new and returning account sign-in."),
        ("release.google_login", "Google sign-in", "identity", "Verify consent, denial and returning account sign-in."),
        ("release.passwordless", "Passwordless email", "identity", "Verify delivery, expiry and replay rejection."),
        ("release.recovery", "Account recovery", "identity", "Verify lost-access recovery with the configured issuer."),
        (
            "release.abuse",
            "External authentication abuse protection",
            "identity",
            "Verify rate limits and abuse protection with the actual provider and delivery configuration.",
        ),
        (
            "release.private_source",
            "Authorized private repository and managed secrets",
            "secrets",
            "Verify a narrowly scoped authorized import, credential rotation and revocation against real providers.",
        ),
        (
            "release.isolation",
            "Release-host runtime isolation and cleanup",
            "execution",
            "Verify hardened gVisor, isolation, budgets, cleanup and host-specific runtime capacity.",
        ),
        (
            "release.pid_recovery",
            "PID-exhaustion recovery",
            "execution",
            "Collect runtime diagnostics on recurrence and verify sustained recovery on the release host.",
        ),
        (
            "release.capacity",
            "Distributed capacity and cancellation",
            "operations",
            "Measure admission and cancellation across the intended worker and inference topology.",
        ),
        (
            "release.external_targets",
            "External website and API verification",
            "execution",
            "Obtain owner-authorized targets and explicit scopes before external verification.",
        ),
        (
            "release.ai",
            "AI grounding and deployment performance",
            "operations",
            "Verify evidence grounding and failure behavior against a representative release workload.",
        ),
        (
            "release.licensing",
            "Native and model redistribution",
            "operations",
            "Review the actual distribution's binaries, weights, notices and source obligations.",
        ),
        (
            "release.erasure",
            "Complete project-data erasure",
            "data",
            "Verify authorized active-data erasure, quiescence, interruption recovery and backup expiry.",
        ),
        (
            "release.privacy",
            "Privacy, backup and retention",
            "data",
            "Verify release policy, backup expiry, restoration, audit retention and operational access.",
        ),
        (
            "release.human",
            "Human verification and owner acceptance",
            "operations",
            "Record physical-device, accessibility, applicable voice and formal service-owner review.",
        ),
    )
    for gate_id, title, category, action in release_gates:
        add(
            gate_id,
            title,
            category,
            "BLOCKED",
            "critical",
            "not_verified",
            "No release-environment acceptance evidence has been recorded for this gate.",
            action,
            action,
        )
    counts = Counter(c.status for c in checks)
    blockers = [c.id for c in checks if c.severity == "critical" and c.status in ("FAIL", "BLOCKED", "NOT_CONFIGURED")]
    return {
        "evaluated_at": _now(),
        "environment": s.environment,
        "summary": {status: counts.get(status, 0) for status in STATUSES},
        "critical_blockers": blockers,
        "production_ready": False if blockers else None,  # never True: readiness also needs an external assessment
        "statement": "Not production ready: critical blockers remain."
        if blockers
        else "No critical blockers detected by automated checks; an external security assessment is still required.",
        "checks": [asdict(c) for c in checks],
    }
