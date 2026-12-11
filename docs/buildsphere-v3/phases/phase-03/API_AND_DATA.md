# API, data and authentication lifecycle

Backend auth endpoints require the existing service API key. Browser clients use Next server handlers, which hold that key. Private backend routes additionally require a verified caller session and the existing tenant permission checks.

| Contract | Request | Result and boundary |
|---|---|---|
| GET /auth/config | server credential | Existing configuration plus non-secret methods array; no connection secret |
| POST /auth/oidc/login | binding 32–256 characters, optional return_to <=200, optional provider github/google/email | Authorization URL through configured issuer; selected method must be allowlisted, unavailable method 503 |
| POST /auth/oidc/callback | code, state, browser binding | Verified identity, new opaque session, expiry and safe local return path; generic failure |
| POST /auth/onboarding | Bearer session and name trimmed nonempty <=200; extra fields forbidden | ready and organization_id; verified current user only; existing membership retained or own private internal namespace created |
| POST /auth/logout | Bearer session | Revocation result and issuer logout URL where supported |
| GET /auth/sessions | Bearer session | Caller session metadata, never tokens |
| DELETE /auth/sessions/{id} | Bearer session | Own-session revocation; no cross-user administration |
| POST /auth/sessions/revoke-all | Bearer session | Revoke caller's sessions |
| GET /api/auth/options | browser | Non-secret availability and methods only |
| POST /api/auth/onboarding | Same-origin cookie request and name | Server-to-server forwarding; invalid origin 403, missing session 401 |

The browser starts login through /api/auth/login. Existing PKCE, nonce, single-use state and browser-binding cookie validation protect callback. The backend verifies issuer, audience, signature, expiry and verified identity before provisioning an allowed account. Identity keys are issuer plus subject. Emails alone never merge accounts. Backend session tokens are opaque and stored hashed in the database. Browser session cookies remain httpOnly, Secure in production and SameSite=Lax. Existing absolute and idle session expiry and user-owned revocation remain authoritative.

Authenticated writes enforce Origin against the canonical browser origin. A reverse proxy deployment must set BUILDSPHERE_PUBLIC_ORIGIN to its exact external origin. Unsafe return paths including control characters and backslashes are rejected. Protected Next routes validate the session with the backend; APIs independently enforce authorization. A logout transport/server failure retains the cookie and displays retry feedback instead of claiming revocation.

## Database migration

No schema migration is introduced. Existing User, AuthIdentity, AuthLoginState, AuthSession, Organization and membership records satisfy this phase. Onboarding creates its namespace and OWNER membership in one transaction. PostgreSQL serializes the user row; SQLite uniqueness and rollback protect competing creation. A conflict never joins an arbitrary namespace: both the reserved slug and this verified user's membership must exist. Repeated onboarding reuses current memberships. Generated namespace labels are bounded to the existing 200-character database column while retaining the full validated profile name.

## Environment and operations

Use [Auth0 setup](AUTH0_SETUP.md) and the root/web .env.example files. New optional settings are OIDC_BROKER_PARAMETER, OIDC_GITHUB_HINT, OIDC_GOOGLE_HINT, OIDC_EMAIL_HINT and web BUILDSPHERE_PUBLIC_ORIGIN. Auth0 uses connection; existing Keycloak kc_idp_hint remains supported. Values are server-configured names rather than request-supplied endpoints. Leave blanks until actually configured. Secrets belong in ignored environment files or deployment secret storage, never NEXT_PUBLIC variables. Existing development identity remains explicitly restricted and visibly warned. Production must use oidc and disable the development override.
