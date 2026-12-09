# Frontend release artifact

The interface is packaged as a Linux Next.js standalone image. This supersedes the older audit's missing-web-image finding; it does not supply a production infrastructure stack or deploy the application.

Build from the repository root:

```sh
docker build -t buildsphere-web:review -f web/Dockerfile web
```

The official Node 24 bookworm-slim multi-platform manifest is pinned by digest. Dependencies install from the existing lockfile; the build context uses an allowlist, excluding all environment files, host dependencies, protected AGENTS.md and local review data. Runtime contains the standalone server, browser assets, self-hosted font/license and React Bits license, and runs as the existing unprivileged node user. No API key, identity or provider configuration is supplied during the build.

Run the isolated artifact smoke check in Bash, without publishing any ports:

```sh
docker run --rm -i --read-only --tmpfs /tmp:rw,noexec,nosuid,size=32m \
  --cap-drop ALL --security-opt no-new-privileges \
  buildsphere-web:review node --input-type=module < web/scripts/smoke-container.mjs
```

PowerShell equivalent:

```powershell
Get-Content -Raw web/scripts/smoke-container.mjs | docker run --rm -i --read-only --tmpfs /tmp:rw,noexec,nosuid,size=32m --cap-drop ALL --security-opt no-new-privileges buildsphere-web:review node --input-type=module
```

The check starts the actual server inside its container, confirms non-root execution and absent environment files, checks production identity refusal, security headers, static assets and the exact font hash, and verifies that a harmless runtime sentinel never reaches HTML or browser assets. The container is disposable and binds only its own loopback interface during the smoke check. It never calls a real API or model. GitHub's existing Docker job now builds and runs the same checks in addition to all its original integration/browser steps.

The image's default command is node server.js. Runtime settings include PORT/HOSTNAME, BUILDSPHERE_API_URL and BUILDSPHERE_API_KEY, and the chosen production authentication configuration. Supply server-only values through the deployment environment or secret manager. The unconfigured production image refuses development identity by default. OIDC, TLS ingress, private API networking, database/artifact infrastructure, hardened worker runtime, backups and provider budgets must be configured and verified by the release operator; see ADR-022 and the existing production preflight/runbook. Never use the local review's unverified identity for a public release.

The container HEALTHCHECK confirms service liveness only. HTTP success from the session endpoint does not certify authentication, API connectivity, provider readiness or production configuration. No deployment, registry push or merge is performed by this work. The local personal-review website continues using the existing safe loopback launcher and preserved database.

## Observed local artifact validation

The final Dockerfile built successfully on the local Linux Docker engine. Its smoke check passed with a read-only root filesystem, temporary /tmp, all capabilities dropped and no-new-privileges: non-root user, no environment files, production identity refusal, security headers, 14 served static assets, exact self-hosted font hash, and no runtime test key in HTML/assets. No host port was published. These checks are repeated on the exact pushed SHA in GitHub CI. This is artifact/behavior evidence, not a certification of every base operating-system package or an externally configured deployment.
