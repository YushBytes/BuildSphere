# ADR-012: A provider-neutral identity boundary; the dev header is not authentication

- **Status:** Accepted (2026-12-03)
- **Context:** The product owner chose managed authentication but has not chosen a vendor. Until then, the `X-User-Id` header is a development stub, and it must not be presented as real authentication.

## Decision

- **Boundary:** `src/platform/identity.py` defines two things:
  - `Principal(user_id, method, verified, issuer, subject)`;
  - the `IdentityResolver` protocol.
  `get_current_user()` resolves a principal through the configured resolver and loads the user. Authorization (organization membership, roles, project access) depends only on that user.
- **Modes** (`AUTH_MODE`):
  - `dev_header` is the only implemented mode. It returns `verified=False`. Anyone holding the service API key can claim any user id. It is refused in production unless `ALLOW_DEV_IDENTITY_HEADER` is explicitly enabled.
  - Any other value fails at startup. No mode silently falls back to trusting a header.
  - A missing identity returns `401`.
- **Requirements for a managed-provider resolver** (for when a vendor is chosen):
  - verify the signature against the provider's published keys, plus issuer, audience, expiry and not-before;
  - map `(issuer, subject)` to a platform user through an explicit link table, never by e-mail alone;
  - return `None` (giving 401) for anything it cannot verify;
  - never log tokens.

## Consequences

- Switching to a managed provider adds one resolver and a link table. Routes and authorization logic do not change.
- Until then, BuildSphere must not be exposed to real users. The service API key protects the deployment, not individual users.
