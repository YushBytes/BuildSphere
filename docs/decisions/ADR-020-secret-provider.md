# ADR-020: Secrets live in an external secret store; BuildSphere keeps references

- Status: Accepted (Phase 12). Implemented and tested; **not yet operational** (no secret store configured).

## Context

Delivery needs repository and deployment credentials. Phase 9 only had `disabled` and a development environment
provider. Writing a homemade encrypted vault would mean owning key management and cryptography we cannot certify.

## Decision

- A secret-store contract (`put`, `get(version)`, `disable_versions`, `destroy`) with these adapters:
  - `disabled` (default, fails closed);
  - `memory` (tests only; refused at startup in production);
  - **HashiCorp Vault KV v2** over its documented HTTP API. HTTPS only, no redirects, bounded responses, and provider
    error bodies are never propagated. The Vault token is a bootstrap secret supplied through the environment.
- BuildSphere stores **metadata and references only**: scope (organization, project, environment), name, purpose,
  provider path, current version, state, and access counters. Values never touch its database, logs, audit records,
  responses or LLM context.
- Lifecycle:
  - **create** stores the value in the store;
  - **rotate** writes a new version and destroys the previous one;
  - **revoke** marks the secret revoked first, so it can never resolve again, then destroys its versions;
  - **delete** makes the store forget the secret and keeps the metadata for audit.
- Resolution happens only for code acting in the exact organization, project, environment (when set) and purpose,
  while the secret is active, at its current version. Every resolution is audited.
- Delivery environments reference managed secrets as `secret:<id>`. The reference is checked when created and again
  at deploy time.
- Platform-level provider credentials (the GitHub App key) are read from the store by path (`store:<path>#<version>`).

## Why Vault KV v2 first

It is self-hostable and vendor-neutral (open API, and compatible implementations exist), versioned, and encrypts at
rest. Cloud secret managers can be added as further adapters behind the same contract without changing the domain.

## Consequences

Production secret access fails closed until an operator configures a store. Readiness distinguishes "configured"
from "a secret has actually been resolved through it".
