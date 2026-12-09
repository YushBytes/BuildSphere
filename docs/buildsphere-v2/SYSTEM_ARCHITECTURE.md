# System architecture

Next.js pages use TanStack Query and typed functions in `web/src/lib/api/endpoints.ts`. The same-origin API proxy applies the server-side identity before forwarding to FastAPI. The project router or service authorizes access. Identity, organization and immutable resource identifiers must accompany any cross-feature navigation.

FastAPI registers distinct intelligence, repository, workflow, sandbox, quality, recovery, delivery and benchmark routers. Workers perform asynchronous jobs. Migrations and persisted artifacts supply authoritative history. SSE exposes ordered workflow events. See [cross-system integration](../architecture/END_TO_END_INTEGRATION.md).

Implemented additions include personal project conversations with citations and private SSE, bounded source access, an append-only shared decision journal and a lazy-loaded scene consuming the existing graph. Preserve the original analysis ID with each evidence reference. Store the comparison analysis ID separately when displaying change over time.
