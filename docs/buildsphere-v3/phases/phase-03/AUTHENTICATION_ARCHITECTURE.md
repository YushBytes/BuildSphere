# Phase 3 authentication architecture

The authoritative master specification requires unified GitHub-first, Google and passwordless email access, account session restoration, and no compulsory organization management. The Phase 3 prompt's conditional local-password guidance does not select a password system.

Reuse the installed OIDC relying party and existing AuthIdentity, AuthLoginState and AuthSession tables. OIDC discovery, signature/issuer/audience/nonce validation, PKCE, single-use browser-bound state and hashed opaque sessions remain authoritative. GitHub and Google are selected through explicitly configured identity-broker connections. A passwordless email connection is likewise delegated to the configured issuer and its delivery infrastructure. No provider hint is accepted without a server-side allowlist.

The default configuration has no configured social or passwordless connection. Named buttons are shown only for configured connections. No frontend request can supply a provider endpoint. Existing secure generic OIDC entry remains available when an issuer is configured.

Account creation uses the issuer's verified identity and the existing opt-in auto-provision setting. Existing accounts are never linked solely by email. Linking remains an authenticated operator action. There is no password database or independent email-token implementation.

Verified onboarding reuses the existing tenant and membership model. Accounts with membership retain it. Accounts with no membership receive a private internal namespace in one transaction, keyed to their verified user ID. No user-supplied namespace, user identifier or role is accepted. Repeated requests reuse the namespace. No schema migration is required.

Browser write endpoints now enforce same-origin requests when using session cookies. Logout confirms backend revocation before clearing the cookie and reports a retryable failure when revocation cannot be confirmed.

External GitHub/Google credentials, a configured OIDC broker and passwordless mail delivery are external configuration dependencies. Their real-provider acceptance remains blocked until configured and exercised. Deterministic signed-identity tests prove the relying party behavior and do not count as external provider verification.


The owner subsequently authorized provider selection. [Auth0 Universal Login is selected](PROVIDER_SELECTION.md), with [owner setup instructions](AUTH0_SETUP.md). Self-hosted alternatives remain documented migration options.


## Owner-approved timing

External provider setup/verification is deferred until pre-production deployment and release readiness under [conditional development acceptance](DEVELOPMENT_ACCEPTANCE.md). The architecture, production requirements and [Auth0 guide](AUTH0_SETUP.md) are preserved. Existing explicitly enabled local development identity and isolated signed OIDC tests remain available without credentials. External criteria remain unverified; do not configure providers now.
