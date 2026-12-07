# ADR-012: A provider-neutral identity boundary; the dev header is not authentication

- **Status:** Superseded for provider configuration by [ADR-019](ADR-019-production-authentication.md); the development identity warning and principal boundary remain applicable.
- **Context:** The product owner chose managed authentication but has not chosen a vendor. Until then, the `X-User-Id` header is a development stub, and it must not be presented as real authentication.

## Decision

- **Boundary:** `src/platform/identity.py` defines two things:
  - `Principal(user_id, method, verified, issuer, subject)`;
  - the `IdentityResolver` protocol.
  `get_current_user()` resolves a principal through the configured resolver and loads the user. Authorization (organization membership, roles, project access) depends only on that user.
- **Modes** (`AUTH_MODE`): `dev_header` returns `verified=False` and must stay in development; `oidc` is implemented under ADR-019. Unknown values fail at startup and missing identity returns `401`.

## Consequences

- OIDC provider-neutral implementation and verification requirements are recorded in ADR-019. The service API key protects the service boundary and is not a substitute for per-user authentication.
