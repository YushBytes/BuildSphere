"""
Sandbox job specification (ADR-011; executed since Phase 6 by the Assembly
Sandbox, ADR-015).

v1.0 (Phase 3) defined the shape; v1.1 adds, compatibly and optionally, the
fields the Phase 6 runner needs: the workspace (id + exact revision hash),
the source snapshot, runtime profile, purpose, working directory, approval
reference and correlation id. v1.0 documents still validate.

The runner lives in src/sandbox and executes ONLY inside an isolated OCI
sandbox (never in the API or ordinary worker processes).

Design rules the runner must uphold (validated here where possible):
- deny-by-default: no network unless an explicit egress allowlist is given;
  no host mounts; read-only root filesystem; non-root user; no privilege
  escalation; all Linux capabilities dropped;
- hard, mandatory limits: wall clock, CPU, memory, processes, disk and
  output size — there is no "unlimited";
- inputs and outputs are artifacts referenced by SHA-256 (the artifact
  registry), never host paths; the runner verifies hashes before use;
- images are pinned by digest, never by mutable tag;
- secrets are never placed in the job spec; at most named references the
  runner resolves from its own store, and only for allowlisted jobs;
- identity comes from trusted IDs (organization, project, run, task) set by
  Boom, never from job input.
"""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

SANDBOX_CONTRACT: Literal["buildsphere.sandbox-job"] = "buildsphere.sandbox-job"
SANDBOX_SCHEMA_VERSION: Literal["1.1"] = "1.1"
SUPPORTED_SCHEMA_VERSIONS = ("1.0", "1.1")

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Uuid = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")]


def _no_dot_segments(value: str) -> str:
    if any(part in (".", "..") for part in value.split("/")):
        raise ValueError("path segments '.' and '..' are not allowed")
    return value


# Relative, slash-separated, no empty/absolute/dot segments.
RelPath = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$", max_length=200),
    AfterValidator(_no_dot_segments),
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ImageRef(_Strict):
    # Pinned by digest: "[registry[:port]/]name@sha256:<64 hex>" (the port form was added compatibly in Phase 7)
    reference: Annotated[
        str, StringConstraints(pattern=r"^(?:[a-z0-9][a-z0-9.-]*:[0-9]{1,5}/)?[a-z0-9./_-]{1,200}@sha256:[0-9a-f]{64}$")
    ]


class InputArtifact(_Strict):
    artifact_id: Uuid
    sha256: Sha256
    mount_path: RelPath  # relative to the sandbox's read-only /inputs


class OutputSpec(_Strict):
    path: RelPath  # relative to the sandbox's writable /outputs
    name: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    media_type: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    max_bytes: int = Field(ge=1, le=100 * 1024 * 1024)


class ResourceLimits(_Strict):
    wall_clock_seconds: int = Field(ge=1, le=3600)
    cpu_millicores: int = Field(ge=100, le=8000)
    memory_mib: int = Field(ge=64, le=16384)
    max_processes: int = Field(ge=1, le=1024)
    disk_mib: int = Field(ge=16, le=20480)
    max_output_bytes: int = Field(ge=1, le=512 * 1024 * 1024)


class NetworkPolicy(_Strict):
    mode: Literal["none", "allowlist"] = "none"
    # host:port entries, only with mode="allowlist"
    egress_allowlist: list[Annotated[str, StringConstraints(pattern=r"^[a-z0-9.-]{1,253}:[0-9]{1,5}$")]] = Field(
        default_factory=list, max_length=20
    )

    @model_validator(mode="after")
    def _consistent(self) -> "NetworkPolicy":
        if self.mode == "none" and self.egress_allowlist:
            raise ValueError("egress_allowlist requires mode='allowlist'")
        if self.mode == "allowlist" and not self.egress_allowlist:
            raise ValueError("mode='allowlist' requires at least one entry")
        return self


class SecurityProfile(_Strict):
    # Fixed values: the contract does not allow weakening them.
    read_only_root_filesystem: Literal[True] = True
    run_as_non_root: Literal[True] = True
    allow_privilege_escalation: Literal[False] = False
    drop_all_capabilities: Literal[True] = True
    host_mounts: Literal[False] = False


class WorkspaceRef(_Strict):
    workspace_id: Uuid
    # Hash of the workspace manifest the job runs against; any change to the workspace changes it.
    revision_sha256: Sha256


class SandboxJobSpec(_Strict):
    contract: Literal["buildsphere.sandbox-job"] = SANDBOX_CONTRACT
    # Default "1.0" keeps Phase 3 documents valid; the Phase 6 control plane always writes "1.1".
    schema_version: Literal["1.0", "1.1"] = "1.0"
    job_id: Uuid
    organization_id: Uuid
    project_id: Uuid
    run_id: Uuid
    task_id: Uuid
    image: ImageRef
    command: list[Annotated[str, StringConstraints(min_length=1, max_length=1000)]] = Field(min_length=1, max_length=64)
    environment: dict[
        Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{0,63}$")],
        Annotated[str, StringConstraints(max_length=4096)],
    ] = Field(default_factory=dict, max_length=64)
    secret_refs: list[Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,64}$")]] = Field(
        default_factory=list, max_length=10
    )
    inputs: list[InputArtifact] = Field(default_factory=list, max_length=100)
    outputs: list[OutputSpec] = Field(default_factory=list, max_length=100)
    limits: ResourceLimits
    network: NetworkPolicy = Field(default_factory=NetworkPolicy)
    security: SecurityProfile = Field(default_factory=SecurityProfile)
    # v1.1 (optional for v1.0 documents)
    workspace: WorkspaceRef | None = None
    snapshot_id: Uuid | None = None
    runtime_profile: Literal["hardened", "standard", "fake"] | None = None
    purpose: Literal["build", "test", "lint", "typecheck", "install", "run", "preview", "custom"] | None = None
    working_dir: RelPath | None = None
    approval_id: Uuid | None = None
    correlation_id: Uuid | None = None

    @model_validator(mode="after")
    def _v11_requirements(self) -> "SandboxJobSpec":
        if self.schema_version == "1.1" and (
            self.workspace is None or self.runtime_profile is None or self.purpose is None
        ):
            raise ValueError("schema 1.1 requires workspace, runtime_profile and purpose")
        return self

    @model_validator(mode="after")
    def _no_secrets_in_environment(self) -> "SandboxJobSpec":
        suspicious = ("KEY", "SECRET", "TOKEN", "PASSWORD", "CREDENTIAL")
        leaked = [k for k in self.environment if any(s in k for s in suspicious)]
        if leaked:
            raise ValueError(f"secret-like environment variables must use secret_refs: {leaked}")
        if sum(o.max_bytes for o in self.outputs) > self.limits.max_output_bytes:
            raise ValueError("declared outputs exceed limits.max_output_bytes")
        return self


__all__ = [
    "SandboxJobSpec",
    "SANDBOX_CONTRACT",
    "SANDBOX_SCHEMA_VERSION",
    "SUPPORTED_SCHEMA_VERSIONS",
    "ResourceLimits",
    "NetworkPolicy",
    "WorkspaceRef",
    "OutputSpec",
    "ImageRef",
]
