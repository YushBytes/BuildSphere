# ADR-019: Production authentication through a provider-neutral OIDC boundary

- Status: Accepted (Phase 12). Implemented and tested; **not yet operational** (no identity provider configured).
- Supersedes the "no vendor yet" stance of ADR-012 for the protocol; the vendor is still open.

## Context

Up to Phase 11 the API identified users by an unverified `X-User-Id` header behind a shared service key, and
production could re-enable it with a flag. BuildSphere needs verified identities without silently adopting a vendor
or asking the user to create an account.

## Options evaluated

| Option | Security | Operations | Deployment fit | Cost | Lock-in | Developer experience |
|---|---|---|---|---|---|---|
| **Generic OIDC relying party (chosen)** | Standard, auditable verification (PKCE, nonce, JWKS) | Configure issuer, client and redirect | Any OIDC provider: managed (Auth0, Okta, Entra ID, Google), self-hosted (Keycloak, Authentik, Dex) | Provider-dependent; can be free (self-hosted) | Low: change three settings | One login route |
| Vendor SDK (for example a hosted auth widget) | Good, but opaque | Low | Tied to the vendor | Per user | High | Fast to start |
| Self-built username and password | Password storage, reset, MFA and lockout to build and audit | High | Any | Free | None | Poor; easy to get wrong |
| Proxy-level auth (oauth2-proxy and similar) | Good at the edge; the API still needs identity | Medium | Needs a proxy in front | Free | Low | Identity reaches the API as headers to trust |

## Decision

- The backend implements an OIDC relying party: authorization code with PKCE S256, state, nonce, and ID-token
  verification with PyJWT. Verification checks:
  - allow-listed asymmetric algorithms only (never `none` or HMAC);
  - the exact issuer, with discovery cross-checked;
  - the audience, and `azp` when there are several audiences;
  - `exp`, `iat` and `nbf` with at most 300 s of skew;
  - the nonce;
  - keys from the issuer's JWKS, with rate-limited refresh for key rotation.
- Login state is stored server-side and is single-use, expiring and bound to the browser through a random binding
  value in an httpOnly cookie on the web server.
- Sessions are opaque random tokens, stored only as SHA-256. They have absolute (8 h) and idle (1 h) expiry, logout,
  revoke-one and revoke-all.
- Identities link by `(issuer, subject)`, never by e-mail. A new identity becomes a user only with
  `OIDC_AUTO_PROVISION=true` and a verified e-mail that does not collide with an existing user. Existing users are
  linked by an operator (`scripts/ops.py link-identity`).
- Login never grants organization membership; owners and admins add members.
- The Next.js server is the only browser-facing component. It keeps the session in an httpOnly, SameSite=Lax cookie
  (Secure in production builds) and forwards it as `Authorization: Bearer`. Page code never sees tokens, and no
  browser storage is used.
- Production defaults to `AUTH_MODE=oidc` and refuses `dev_header` at startup, with no override.

## Consequences

- Operators choose any OIDC provider; the migration path to one is configuration only.
- Until a provider is configured, production cannot start in `dev_header` mode. Development keeps the labelled
  development identity.
- Readiness reports production authentication as `operationally_tested` only after a real login has been recorded.
