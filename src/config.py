"""
Single source of truth for all environment-derived configuration.

Every other module should import `get_settings()` from here instead of
calling `load_dotenv()` / `os.getenv()` / `genai.configure()` itself.
"""
import json
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, List

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _flag(value: str) -> bool:
    return value.strip().lower() in ("1", "true", "yes")


DEFAULT_SANDBOX_IMAGES = {
    # Curated, digest-pinned execution images. Never user-supplied.
    "python-3.12": "python@sha256:aa943ce411423c7582288f18707ff66eddcbaeb510502d747a72aeb34f30d159",
}
# Optional "host:port/" registry prefix (e.g. a private registry); always pinned by digest.
_DIGEST_REF = re.compile(r"^(?:[a-z0-9][a-z0-9.-]*:[0-9]{1,5}/)?[a-z0-9./_-]{1,200}@sha256:[0-9a-f]{64}$")


def _sandbox(environment: str) -> dict[str, Any]:
    production = environment.lower() == "production"
    backend = _choice("SANDBOX_BACKEND", "disabled", ("disabled", "docker", "fake"))
    isolation = _choice("SANDBOX_ISOLATION", "hardened", ("hardened", "standard"))
    if production and backend == "fake":
        raise ValueError("SANDBOX_BACKEND=fake is not allowed when ENVIRONMENT=production")
    if production and backend == "docker" and isolation != "hardened":
        raise ValueError("ENVIRONMENT=production requires SANDBOX_ISOLATION=hardened (gVisor runsc)")
    runtime = os.getenv("SANDBOX_OCI_RUNTIME", "runsc" if isolation == "hardened" else "runc").strip()
    if isolation == "hardened" and runtime != "runsc":
        raise ValueError("SANDBOX_ISOLATION=hardened requires SANDBOX_OCI_RUNTIME=runsc")
    images = dict(DEFAULT_SANDBOX_IMAGES)
    if raw := os.getenv("SANDBOX_IMAGES", "").strip():
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("SANDBOX_IMAGES must be a JSON object of name -> image@sha256:digest")
        images = parsed
    for name, ref in images.items():
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", str(name)) or not _DIGEST_REF.match(str(ref)):
            raise ValueError(f"SANDBOX_IMAGES entry {name!r} must be pinned by digest (name@sha256:...)")
    return {
        "sandbox_backend": backend, "sandbox_isolation": isolation, "sandbox_oci_runtime": runtime,
        "sandbox_docker_binary": os.getenv("SANDBOX_DOCKER_BINARY", "docker"), "sandbox_images": images,
        "sandbox_max_concurrent_per_org": _positive("SANDBOX_MAX_CONCURRENT_PER_ORG", 4),
        "sandbox_max_concurrent_per_project": _positive("SANDBOX_MAX_CONCURRENT_PER_PROJECT", 2),
        "sandbox_workspace_ttl_hours": _positive("SANDBOX_WORKSPACE_TTL_HOURS", 72),
        "sandbox_max_log_bytes": _positive("SANDBOX_MAX_LOG_BYTES", 1024 * 1024),
        "sandbox_max_artifacts": _positive("SANDBOX_MAX_ARTIFACTS", 100),
        "sandbox_tmp_mib": _positive("SANDBOX_TMP_MIB", 128),
    }


def _quality() -> dict[str, Any]:
    # Quality Guardian (Phase 7, ADR-016). Execution images are names from SANDBOX_IMAGES (digest-pinned);
    # the advisory database is an offline OSV-format bundle (no network access at scan time).
    return {
        "quality_base_image": os.getenv("QUALITY_BASE_IMAGE", "python-3.12").strip(),
        "quality_tool_image": os.getenv("QUALITY_TOOL_IMAGE", "python-3.12").strip(),
        "quality_advisory_db": os.getenv("QUALITY_ADVISORY_DB", "").strip(),
        "quality_max_findings": _positive("QUALITY_MAX_FINDINGS", 5000),
    }


def _delivery(environment: str) -> dict[str, Any]:
    # Delivery Platform's legacy env credential provider defaults to `disabled` (fail closed). Managed
    # credentials resolve through the platform SECRET_PROVIDER contract. `dev_env` and fake providers are
    # refused in production.
    production = environment.lower() == "production"
    secrets = _choice("DELIVERY_SECRET_PROVIDER", "disabled", ("disabled", "dev_env"))
    fakes = _flag(os.getenv("DELIVERY_FAKE_PROVIDERS", "false"))
    if production and secrets == "dev_env":
        raise ValueError("DELIVERY_SECRET_PROVIDER=dev_env is not allowed when ENVIRONMENT=production")
    if production and fakes:
        raise ValueError("DELIVERY_FAKE_PROVIDERS is not allowed when ENVIRONMENT=production")
    return {
        "delivery_secret_provider": secrets, "delivery_fake_providers": fakes,
        "delivery_build_image": os.getenv("DELIVERY_BUILD_IMAGE", "python-3.12").strip(),
        "delivery_max_artifact_bytes": _positive("DELIVERY_MAX_ARTIFACT_BYTES", 50 * 1024 * 1024),
    }


def _secret_provider(environment: str) -> str:
    provider = _choice("SECRET_PROVIDER", "disabled", ("disabled", "vault", "memory"))
    if provider == "memory" and environment.lower() == "production":
        raise ValueError("SECRET_PROVIDER=memory is a test provider and is not allowed when ENVIRONMENT=production")
    return provider


def _choice(name: str, default: str, allowed: tuple[str, ...]) -> str:
    value = os.getenv(name, default).strip().lower()
    if value not in allowed:
        raise ValueError(f"{name} must be one of {allowed}")
    return value


def _positive(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _llm_provider(environment: str) -> str:
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    if provider == "fake" and environment.lower() == "production":
        raise ValueError("LLM_PROVIDER=fake is not allowed when ENVIRONMENT=production")
    return provider


def _auth_mode(environment: str) -> str:
    # Production defaults to OIDC and can never use the development identity (Phase 12, ADR-019).
    default = "oidc" if environment.lower() == "production" else "dev_header"
    mode = os.getenv("AUTH_MODE", default).strip().lower()
    from src.platform.identity import SUPPORTED_AUTH_MODES

    if mode not in SUPPORTED_AUTH_MODES:
        # Fail closed: an unknown mode must never fall back to trusting a header.
        raise ValueError(f"AUTH_MODE must be one of {SUPPORTED_AUTH_MODES}; got {mode!r}")
    return mode


def _algorithms(raw: str) -> tuple[str, ...]:
    from src.platform.auth.oidc import ALLOWED_ALGORITHMS

    algs = tuple(a.strip() for a in raw.split(",") if a.strip())
    bad = [a for a in algs if a not in ALLOWED_ALGORITHMS]
    if bad or not algs:
        raise ValueError(f"OIDC_ALGORITHMS must be a subset of {ALLOWED_ALGORITHMS}; got {raw!r}")
    return algs


def _rate_limits() -> dict[str, Any]:
    backend = _choice("RATE_LIMIT_BACKEND", "database", ("database", "disabled"))
    return {
        "rate_limit_backend": backend,
        "rate_limit_ip_per_minute": _positive("RATE_LIMIT_IP_PER_MINUTE", 1200),
        "rate_limit_user_per_minute": _positive("RATE_LIMIT_USER_PER_MINUTE", 600),
        "rate_limit_org_per_minute": _positive("RATE_LIMIT_ORG_PER_MINUTE", 3000),
        "rate_limit_auth_per_minute": _positive("RATE_LIMIT_AUTH_PER_MINUTE", 30),
        "rate_limit_write_per_minute": _positive("RATE_LIMIT_WRITE_PER_MINUTE", 240),
        "rate_limit_trust_forwarded": _flag(os.getenv("RATE_LIMIT_TRUST_FORWARDED", "false")),
    }


def production_problems(s: "Settings") -> list[str]:
    """
    Every reason this configuration must not run as ENVIRONMENT=production (Phase 12). Startup fails when the
    list is not empty, so insecure or development settings can never be deployed silently.
    """
    problems: list[str] = []
    if s.auth_mode != "oidc":
        problems.append("AUTH_MODE must be oidc (the development identity is never accepted in production)")
    if s.allow_dev_identity_header:
        problems.append("ALLOW_DEV_IDENTITY_HEADER must be false")
    if not s.oidc_issuer.startswith("https://"):
        problems.append("OIDC_ISSUER must be an https:// issuer")
    if not s.oidc_client_id:
        problems.append("OIDC_CLIENT_ID is required")
    if not s.oidc_redirect_uri.startswith("https://"):
        problems.append("OIDC_REDIRECT_URI must be an https:// URL")
    if len(s.api_key) < 32:
        problems.append("API_KEY must be at least 32 characters")
    if not s.database_url.startswith("postgresql"):
        problems.append("DATABASE_URL must point to PostgreSQL")
    if any(o == "*" or not o.startswith("https://") for o in s.cors_allowed_origins):
        problems.append("CORS_ALLOWED_ORIGINS must list https:// origins only (no wildcard)")
    if s.rate_limit_backend != "database":
        problems.append("RATE_LIMIT_BACKEND must be database (shared across workers and instances)")
    if s.secret_provider not in ("disabled", "vault"):
        problems.append("SECRET_PROVIDER must be vault (or disabled, which fails closed)")
    if s.secret_provider == "vault" and not s.vault_address.startswith("https://"):
        problems.append("VAULT_ADDR must be an https:// address")
    if s.fake_llm_script:
        problems.append("FAKE_LLM_SCRIPT must be empty")
    if s.metrics_token and len(s.metrics_token) < 32:
        problems.append("METRICS_TOKEN must be at least 32 characters when set")
    return problems


def _budget_policy(environment: str) -> str:
    policy = os.getenv("LLM_BUDGET_POLICY", "enforce").strip().lower()
    if policy not in ("enforce", "unrestricted"):
        raise ValueError("LLM_BUDGET_POLICY must be 'enforce' or 'unrestricted'")
    if policy == "unrestricted" and environment.lower() == "production":
        # Fail closed: production may never run without budget enforcement.
        raise ValueError("LLM_BUDGET_POLICY=unrestricted is not allowed when ENVIRONMENT=production")
    return policy


def _pricing(raw: str) -> dict[str, Any]:
    if not raw.strip():
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("LLM_PRICING must be a JSON object")
    return data


def _split_csv(value: str) -> List[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    environment: str = "development"

    # LLM provider (only providers with a real adapter are accepted; see src/llm/factory.py)
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    # Per-request timeout for LLM calls. Without one, a hung provider call
    # would hold a Boom stage (and its lease heartbeat) forever.
    llm_request_timeout_seconds: float = 60.0
    # Total attempts per LLM request for transient failures (429/5xx/timeouts).
    llm_max_attempts: int = 3
    # Opt-in native JSON-schema enforcement by Gemini (responses are always validated locally).
    gemini_native_json_schema: bool = False

    # LLM usage budgets (ADR-008). "enforce": every provider attempt needs an enabled
    # organization budget; "unrestricted" (development only) records usage without limits.
    llm_budget_policy: str = "enforce"
    # Optional pricing per model: {"model": {"input_per_mtok_micros": int, "output_per_mtok_micros": int}}
    llm_pricing: dict = field(default_factory=dict)
    # Safety caps on tokens one task / one run may reserve (configurable, not a money budget).
    llm_task_max_tokens: int = 300_000
    llm_run_max_tokens: int = 2_000_000

    # API auth
    api_key: str = ""

    # CORS
    cors_allowed_origins: List[str] = field(default_factory=lambda: ["http://localhost:3000"])

    # Filesystem containment for generated / healed projects
    workspace_root: Path = PROJECT_ROOT / "outputs"

    # Largest accepted request body (413 above this).
    max_request_bytes: int = 1_048_576

    # Platform database (SQLAlchemy connection URL, e.g. postgresql+psycopg2://...)
    database_url: str = ""

    # The X-User-Id header is an unverified development stub, NOT authentication. It is honored only
    # outside production; production_problems() refuses it with no override.
    allow_dev_identity_header: bool = True
    # Identity resolution mode (src/platform/identity.py, ADR-019): dev_header or provider-neutral OIDC.
    auth_mode: str = "dev_header"
    # OIDC relying party (Phase 12, ADR-019). The client secret is a bootstrap secret from the environment.
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = ""
    oidc_redirect_uri: str = ""
    oidc_scopes: str = "openid email profile"
    oidc_algorithms: tuple = ("RS256", "ES256", "PS256")
    oidc_clock_skew_seconds: int = 60
    # New verified identities become users only when enabled; never linked to an existing user by e-mail.
    oidc_auto_provision: bool = False
    oidc_broker_parameter: str = ""
    oidc_github_hint: str = ""
    oidc_google_hint: str = ""
    oidc_email_hint: str = ""
    auth_session_ttl_seconds: int = 8 * 3600
    auth_session_idle_seconds: int = 3600
    auth_login_state_ttl_seconds: int = 600
    # Rate limiting (Phase 12): fixed one-minute windows in the shared database (all workers/instances).
    rate_limit_backend: str = "database"
    rate_limit_ip_per_minute: int = 1200
    rate_limit_user_per_minute: int = 600
    rate_limit_org_per_minute: int = 3000
    rate_limit_auth_per_minute: int = 30
    rate_limit_write_per_minute: int = 240
    rate_limit_trust_forwarded: bool = False
    # Platform secrets (Phase 12, ADR-020): disabled (fail closed) | vault (HashiCorp Vault KV v2) | memory (tests).
    secret_provider: str = "disabled"
    vault_address: str = ""
    vault_token: str = ""
    vault_mount: str = "secret"
    vault_namespace: str = ""
    # GitHub App repository credentials (Phase 12): app id plus a secret reference to its private key.
    github_app_id: str = ""
    github_app_private_key_ref: str = ""
    # Usage reservations left "reserved" longer than this are settled at their reserved size (ADR-008).
    usage_reservation_stale_seconds: int = 3600
    # Bearer token for /metrics (empty: the endpoint requires the service API key).
    metrics_token: str = ""
    # Structured JSON logs (one object per line).
    log_format: str = "text"
    # How long an agent tool-approval request stays decidable (ADR-013).
    agent_approval_ttl_seconds: int = 86_400
    # Deterministic fake LLM script (JSON), only with LLM_PROVIDER=fake outside production.
    fake_llm_script: str = ""
    # Project Intelligence limits (Phase 5, ADR-014). All configurable; none may be "unlimited".
    pi_max_files: int = 5000
    pi_max_file_bytes: int = 512 * 1024
    pi_max_snapshot_bytes: int = 50 * 1024 * 1024
    pi_max_archive_bytes: int = 10 * 1024 * 1024
    pi_max_archive_entries: int = 10_000
    pi_max_uncompressed_bytes: int = 100 * 1024 * 1024
    pi_max_compression_ratio: int = 100
    pi_max_graph_nodes: int = 20_000
    pi_max_graph_edges: int = 60_000
    pi_max_traversal_depth: int = 4
    pi_max_report_bytes: int = 5 * 1024 * 1024
    pi_github_max_requests: int = 300
    pi_github_timeout_seconds: float = 20.0
    # tarball: one archive download per import (default); api: tree + one request per file (small repos)
    pi_github_strategy: str = "tarball"
    # Assembly Sandbox (Phase 6, ADR-015). Execution is refused unless a backend is configured; production
    # accepts only the docker backend with the hardened (gVisor runsc) profile. Fake is for dev/tests only.
    sandbox_backend: str = "disabled"  # disabled | docker | fake
    sandbox_isolation: str = "hardened"  # hardened (runsc) | standard (runc + hardening; non-production only)
    sandbox_oci_runtime: str = "runsc"
    sandbox_docker_binary: str = "docker"
    sandbox_images: dict = field(default_factory=lambda: dict(DEFAULT_SANDBOX_IMAGES))
    sandbox_max_concurrent_per_org: int = 4
    sandbox_max_concurrent_per_project: int = 2
    sandbox_workspace_ttl_hours: int = 72
    sandbox_max_log_bytes: int = 1024 * 1024
    sandbox_max_artifacts: int = 100
    sandbox_tmp_mib: int = 128
    # Quality Guardian (Phase 7, ADR-016).
    quality_base_image: str = "python-3.12"
    quality_tool_image: str = "python-3.12"
    quality_advisory_db: str = ""
    quality_max_findings: int = 5000
    # Delivery Platform (Phase 9, ADR-018).
    delivery_secret_provider: str = "disabled"  # disabled | dev_env (non-production only)
    delivery_fake_providers: bool = False  # deterministic fake repository/deployment providers (dev/tests only)
    delivery_build_image: str = "python-3.12"
    delivery_max_artifact_bytes: int = 50 * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    workspace_root = Path(
        os.getenv("WORKSPACE_ROOT", str(PROJECT_ROOT / "outputs"))
    ).resolve()
    workspace_root.mkdir(parents=True, exist_ok=True)

    environment = os.getenv("ENVIRONMENT", "development")
    dev_header_default = "false" if environment.lower() == "production" else "true"

    settings = Settings(
        environment=environment,
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        llm_request_timeout_seconds=float(os.getenv("LLM_REQUEST_TIMEOUT_SECONDS", "60")),
        llm_provider=_llm_provider(environment),
        llm_max_attempts=max(1, int(os.getenv("LLM_MAX_ATTEMPTS", "3"))),
        gemini_native_json_schema=_flag(os.getenv("GEMINI_NATIVE_JSON_SCHEMA", "false")),
        llm_budget_policy=_budget_policy(environment),
        llm_pricing=_pricing(os.getenv("LLM_PRICING", "")),
        llm_task_max_tokens=int(os.getenv("LLM_TASK_MAX_TOKENS", "300000")),
        llm_run_max_tokens=int(os.getenv("LLM_RUN_MAX_TOKENS", "2000000")),
        api_key=os.getenv("API_KEY", ""),
        cors_allowed_origins=_split_csv(
            os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:3000")
        ),
        workspace_root=workspace_root,
        database_url=os.getenv("DATABASE_URL", ""),
        max_request_bytes=int(os.getenv("MAX_REQUEST_BYTES", "1048576")),
        auth_mode=_auth_mode(environment),
        oidc_issuer=os.getenv("OIDC_ISSUER", "").strip(),
        oidc_client_id=os.getenv("OIDC_CLIENT_ID", "").strip(),
        oidc_client_secret=os.getenv("OIDC_CLIENT_SECRET", ""),
        oidc_redirect_uri=os.getenv("OIDC_REDIRECT_URI", "").strip(),
        oidc_scopes=os.getenv("OIDC_SCOPES", "openid email profile").strip(),
        oidc_algorithms=_algorithms(os.getenv("OIDC_ALGORITHMS", "RS256,ES256,PS256")),
        oidc_clock_skew_seconds=min(300, _positive("OIDC_CLOCK_SKEW_SECONDS", 60)),
        oidc_auto_provision=_flag(os.getenv("OIDC_AUTO_PROVISION", "false")),
        oidc_broker_parameter=os.getenv("OIDC_BROKER_PARAMETER", "").strip(),
        oidc_github_hint=os.getenv("OIDC_GITHUB_HINT", "").strip(),
        oidc_google_hint=os.getenv("OIDC_GOOGLE_HINT", "").strip(),
        oidc_email_hint=os.getenv("OIDC_EMAIL_HINT", "").strip(),
        auth_session_ttl_seconds=min(7 * 86400, _positive("AUTH_SESSION_TTL_SECONDS", 8 * 3600)),
        auth_session_idle_seconds=min(86400, _positive("AUTH_SESSION_IDLE_SECONDS", 3600)),
        auth_login_state_ttl_seconds=min(1800, _positive("AUTH_LOGIN_STATE_TTL_SECONDS", 600)),
        **_rate_limits(),
        secret_provider=_secret_provider(environment),
        vault_address=os.getenv("VAULT_ADDR", "").strip(),
        vault_token=os.getenv("VAULT_TOKEN", ""),
        vault_mount=os.getenv("VAULT_KV_MOUNT", "secret").strip() or "secret",
        vault_namespace=os.getenv("VAULT_NAMESPACE", "").strip(),
        github_app_id=os.getenv("GITHUB_APP_ID", "").strip(),
        github_app_private_key_ref=os.getenv("GITHUB_APP_PRIVATE_KEY_REF", "").strip(),
        usage_reservation_stale_seconds=_positive("USAGE_RESERVATION_STALE_SECONDS", 3600),
        metrics_token=os.getenv("METRICS_TOKEN", ""),
        log_format=_choice("LOG_FORMAT", "text", ("text", "json")),
        agent_approval_ttl_seconds=max(60, int(os.getenv("AGENT_APPROVAL_TTL_SECONDS", "86400"))),
        fake_llm_script=os.getenv("FAKE_LLM_SCRIPT", ""),
        pi_max_files=_positive("PI_MAX_FILES", 5000),
        pi_max_file_bytes=_positive("PI_MAX_FILE_BYTES", 512 * 1024),
        pi_max_snapshot_bytes=_positive("PI_MAX_SNAPSHOT_BYTES", 50 * 1024 * 1024),
        pi_max_archive_bytes=_positive("PI_MAX_ARCHIVE_BYTES", 10 * 1024 * 1024),
        pi_max_archive_entries=_positive("PI_MAX_ARCHIVE_ENTRIES", 10_000),
        pi_max_uncompressed_bytes=_positive("PI_MAX_UNCOMPRESSED_BYTES", 100 * 1024 * 1024),
        pi_max_compression_ratio=_positive("PI_MAX_COMPRESSION_RATIO", 100),
        pi_max_graph_nodes=_positive("PI_MAX_GRAPH_NODES", 20_000),
        pi_max_graph_edges=_positive("PI_MAX_GRAPH_EDGES", 60_000),
        pi_max_traversal_depth=_positive("PI_MAX_TRAVERSAL_DEPTH", 4),
        pi_max_report_bytes=_positive("PI_MAX_REPORT_BYTES", 5 * 1024 * 1024),
        pi_github_max_requests=_positive("PI_GITHUB_MAX_REQUESTS", 300),
        pi_github_timeout_seconds=float(os.getenv("PI_GITHUB_TIMEOUT_SECONDS", "20")),
        pi_github_strategy=_choice("PI_GITHUB_STRATEGY", "tarball", ("tarball", "api")),
        **_sandbox(environment),
        **_quality(),
        **_delivery(environment),
        allow_dev_identity_header=os.getenv(
            "ALLOW_DEV_IDENTITY_HEADER", dev_header_default
        ).strip().lower() in ("1", "true", "yes"),
    )
    if settings.is_production and (problems := production_problems(settings)):
        raise ValueError("Refusing to start with an insecure production configuration: " + "; ".join(problems))
    return settings
