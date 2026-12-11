# Authentication provider selection

Decision date 11 December 2026. The owner requested a comparison of managed and self-hosted providers and authorized selection. Auth0 Universal Login is selected for the initial deployment.

| Candidate | Required entry methods | Cost and operations | Architecture and decision |
|---|---|---|---|
| Auth0 managed | GitHub, Google and passwordless email connections | Current free plan lists up to 25,000 active users. Production email delivery and larger-scale plans need review. | Existing OIDC verifier fits directly. Lowest initial identity-service operations burden. Selected. |
| authentik self-hosted | Social OAuth sources and configurable passwordless email flows | Community self-hosting with infrastructure, SMTP, patching and backup responsibilities | Strong privacy/control and portable OIDC. Preferred self-hosted alternative. Current default email claim requires deliberate verified-email configuration. |
| Keycloak self-hosted | GitHub/Google federation, extensible passwordless flows | Community software with infrastructure and upgrade operations | Good OIDC fit. Passwordless email requires additional flow work/extensions and maintenance. |
| ZITADEL cloud/self-hosted | Social identity and passwordless capabilities depend on selected version/configuration | Current cloud free plan lists 100 daily active users; larger plans and self-hosted licensing need review | Portable OIDC alternative. Version-specific behavior and pricing add setup decisions for this project. |

Auth0 is an authentication broker. BuildSphere retains its own opaque session tokens, local user IDs, private source, tenant memberships and authorization. Provider identity is linked by issuer and subject, with verified email required when provisioning. There is no automatic linking merely because emails match.

OIDC reduces application-level coupling. A later issuer migration still needs a controlled identity-link migration and user verification, so changing providers is not a zero-effort switch. Authentication event and profile information is processed by the managed provider. Private project source is not sent as part of this login integration.

Only the existing protocol implementation is reused. No vendor SDK or provider database replaces the BuildSphere architecture. Auth0 Organizations and Management API credentials are unnecessary for this phase. GitHub sign-in does not authorize private repository imports.

The local Docker daemon was unavailable during the audit. Self-hosted provider runtime validation was therefore unavailable. The signed local OIDC test provider verifies application behavior and cannot establish that real Auth0, GitHub, Google or SMTP connections work.

## Sources

Pricing and capabilities were checked on the decision date and should be rechecked before purchase or deployment.

- [Auth0 pricing](https://auth0.com/pricing)
- [Auth0 Universal Login](https://auth0.com/docs/authenticate/login/auth0-universal-login)
- [GitHub connection](https://auth0.com/docs/authenticate/identity-providers/social-identity-providers/github)
- [Google connection](https://auth0.com/docs/authenticate/identity-providers/social-identity-providers/google)
- [Passwordless email OTP](https://auth0.com/docs/authenticate/passwordless/authentication-methods/email-otp)
- [authentik project](https://github.com/goauthentik/authentik)
- [authentik passwordless flows](https://docs.goauthentik.io/add-secure-apps/flows-stages/flow/flows)
- [authentik verified email](https://docs.goauthentik.io/add-secure-apps/providers/oauth2/verify-email-address)
- [Keycloak OIDC](https://www.keycloak.org/securing-apps/oidc-layers)
- [ZITADEL pricing](https://zitadel.com/pricing)
