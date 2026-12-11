# Configure Auth0 for BuildSphere

This is the selected production architecture. External account registration, OAuth apps and delivery credentials require the owner's accounts. Keep secrets in ignored environment files or the deployment secret manager. The application remains fail-closed while these are absent.

## 1. Create the authentication tenant and application

1. Create an Auth0 account and choose a tenant region appropriate for your users and data-handling obligations.
2. Create an application named BuildSphere, using the Regular Web Application type.
3. Enable the authorization-code grant, OIDC and RS256 ID-token signing. Set token endpoint authentication to Basic to match the current confidential-client exchange.
4. Register your exact BuildSphere callback URL. For local development with the web server at localhost port 3000, use `http://localhost:3000/api/auth/callback`. Register the exact HTTPS deployment callback separately. Avoid wildcard callbacks.
5. Register the corresponding application origin and logout destination. Production entries must use your actual HTTPS domain.
6. Copy the issuer from discovery exactly, including a trailing slash if returned. Copy the application Client ID and Client Secret into the backend environment. The secret never belongs in NEXT_PUBLIC variables or browser storage.

These are application values generated in your tenant. None are supplied or invented by this repository. [Application settings](https://auth0.com/docs/get-started/applications/application-settings)

## 2. Configure GitHub

1. In your GitHub account, open Settings, Developer settings, OAuth Apps, then create an OAuth application.
2. Use the callback shown by the Auth0 GitHub connection. This callback goes to Auth0, usually its tenant's `/login/callback`, rather than the BuildSphere application callback.
3. Put the GitHub Client ID and Client Secret into the Auth0 GitHub social connection.
4. Enable that connection for the BuildSphere application.
5. Request identity and verified email access only. Repository and organization-management permissions are outside this login integration.
6. Test sign-in and sign-up using your own test account. Confirm the resulting ID token includes a verified email. Then enable the BuildSphere GitHub hint using the connection's exact name.

Use your own OAuth app for production. [GitHub setup](https://auth0.com/docs/authenticate/identity-providers/social-identity-providers/github)

## 3. Configure Google

1. Create or select your Google Cloud project, configure the consent screen and add the development test users as required.
2. Create an OAuth web-client credential.
3. Register the Auth0 Google connection's callback URL as an authorized redirect. The upstream social callback goes to Auth0.
4. Copy those Google credentials into the Auth0 Google social connection, then enable it for BuildSphere.
5. Limit requested identity scopes to the sign-in profile and email needs.
6. Complete the Google verification/publication steps appropriate to your deployment before opening access to the public.
7. Test the connection, then set BuildSphere's Google hint to its exact Auth0 connection name.

[Google setup](https://auth0.com/docs/authenticate/identity-providers/social-identity-providers/google)

## 4. Configure passwordless email

1. In Auth0 Authentication, Passwordless, enable the Email connection and enable it for the BuildSphere application.
2. Configure the hosted passwordless experience to use an emailed one-time code. Configure sender, templates, code lifetime and abuse protections in Auth0.
3. Configure an appropriate production email provider and verify its sender/domain. Store its credentials in Auth0's delivery configuration.
4. Test delivery to an isolated account, invalid and expired codes, reuse, and sign-in after logout.
5. Enable the BuildSphere email hint only after that flow works.

Auth0's built-in mail provider is intended for testing. A successful local signed-identity test does not verify mail delivery. [Email OTP and delivery](https://auth0.com/docs/authenticate/passwordless/authentication-methods/email-otp)

## 5. Configure the backend

In the backend's ignored environment file, set these names using values from your actual application. Blank values below are deliberate.

```dotenv
AUTH_MODE=oidc
ALLOW_DEV_IDENTITY_HEADER=false
OIDC_ISSUER=
OIDC_CLIENT_ID=
OIDC_CLIENT_SECRET=
OIDC_REDIRECT_URI=
OIDC_SCOPES=openid email profile
OIDC_ALGORITHMS=RS256
OIDC_AUTO_PROVISION=true
OIDC_BROKER_PARAMETER=connection
OIDC_GITHUB_HINT=
OIDC_GOOGLE_HINT=
OIDC_EMAIL_HINT=
```

Common Auth0 connection names are `github`, `google-oauth2` and `email`. Copy the names actually enabled in your tenant. Leaving a hint blank keeps that named option unavailable in BuildSphere.

Set ENVIRONMENT=production only with all required production database, TLS, rate-limit, secret-storage and execution configuration already validated by BuildSphere. The existing startup checks remain authoritative. Auto-provision permits registration only for successfully verified identities.

## 6. Configure the web server

In the web server's ignored environment file set BUILDSPHERE_AUTH_MODE=oidc, BUILDSPHERE_API_URL to the backend URL, BUILDSPHERE_API_KEY to its server credential, and BUILDSPHERE_PUBLIC_ORIGIN to the exact external browser origin (for example your actual HTTPS deployment origin, with no path). This origin controls redirects and cookie-write origin checks behind TLS termination. Remove the development identity override. No OIDC client secret belongs in the frontend bundle.

For local development, use the normal Next.js development server on localhost and the exact registered local callback. For a production build, serve the public application over HTTPS and use the production callback and secure cookies.

## 7. Verify before approval

- Open registration from an anonymous browser and sign in through each enabled method.
- Confirm onboarding and the saved source URL, then reload the existing application.
- Confirm another user's project remains inaccessible.
- Sign out and confirm the previous server session is revoked.
- Exercise expired/replayed callbacks, denied consent and invalid passwordless codes.
- Confirm the normal UI contains no development identity warning because the override is disabled.
- Rerun the Phase 3 browser and security checks against the real configured tenant.

Until these external flows are exercised, their acceptance remains BLOCKED. Send the provider name and completion status in chat when ready. Keep client secrets, mail passwords, authorization codes and session tokens out of chat and screenshots.
