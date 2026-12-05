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
    # Delivery Platform (Phase 9, ADR-018). No production vault is selected: the secret provider defaults to
    # `disabled` (fail closed). `dev_env` and the deterministic fake providers are refused in production.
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


def _auth_mode() -> str:
    mode = os.getenv("AUTH_MODE", "dev_header").strip().lower()
    from src.platform.identity import SUPPORTED_AUTH_MODES

    if mode not in SUPPORTED_AUTH_MODES:
        # Fail closed: an unimplemented mode must never fall back to trusting a header.
        raise ValueError(f"AUTH_MODE must be one of {SUPPORTED_AUTH_MODES}; got {mode!r}")
    return mode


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

    # The X-User-Id header is a development identity stub, NOT authentication
    # (see src/platform/services/auth.py). It is honored by default only
    # outside production; in production it is refused unless explicitly
    # re-enabled, so the stub can't be deployed by accident.
    allow_dev_identity_header: bool = True
    # Identity resolution mode (src/platform/identity.py, ADR-012). Only "dev_header" exists.
    auth_mode: str = "dev_header"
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

    return Settings(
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
        auth_mode=_auth_mode(),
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
