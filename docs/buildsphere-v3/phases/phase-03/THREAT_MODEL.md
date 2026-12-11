# Phase 3 threat model and verification

Assets are source snapshots, AI evidence, session tokens, provider credentials and tenant membership. Trust boundaries separate anonymous browser, Next server, service-key-protected API, identity issuer and database. The public curated sample never queries a private tenant or starts inference.

| Threat | Existing or added control | Verification and limit |
|---|---|---|
| Forged identity / callback substitution | Existing signature, issuer, audience, nonce, PKCE, single-use browser-bound state | Signed-provider negative regressions; browser verified mode oidc with no development override |
| Session theft or fixation | Backend-issued opaque token, hash at rest, httpOnly Secure SameSite cookie; expiry/revocation | Cookie inspection, restoration, logout401; TLS termination must be configured correctly |
| CSRF | Same-origin checks on onboarding, proxy writes, session deletion and logout | Foreign-origin403 plus unit regressions |
| Open redirects | Safe relative return paths and validated canonical origin | Control/backslash and configured-origin regressions |
| Horizontal/vertical escalation | Current user from verified session; strict onboarding fields; existing membership checks | Cross-user403, forged user/role422, isolation security suites |
| Email collision / unsafe linking | Issuer+subject identity; no email-only account merge; audited operator linking | Existing OIDC identity collision/linking tests; no self-service linking UI |
| Brute force / registration abuse | Existing database-backed IP/auth/user/write limits fail closed; issuer login defenses | Existing limiter tests retained; Auth0 abuse settings and mail controls must be configured and externally verified |
| Enumeration / recovery abuse | Generic callback errors; passwordless/recovery delegated to issuer | No local reset-token logging or password store; actual provider enumeration/delivery still blocked |
| XSS / SQL injection | Existing React escaping, server rendering boundaries, SQLAlchemy bound queries; no new HTML injection | Lint/security regression scope; no claim of exhaustive security review |
| Log / secret exposure | Provider secrets and tokens stay server-side; sanitized evidence allowlist | Client bundle scan90 assets; runtime helper logs/TLS keys excluded from publication |
| Availability / provider outage | Configuration unavailable state; callback errors; logout retry feedback | Real error-state screenshot and failed-revoke tests |

Managed identity shares authentication metadata with Auth0 and upstream providers. Operator must select region, retention, contractual terms, production SMTP and account recovery procedures before deployment. Rate limits are not a guarantee against distributed attacks. Local signing-fixture verification cannot establish real social-provider behavior. No compliance, end-to-end encryption or absolute privacy claim is made.
