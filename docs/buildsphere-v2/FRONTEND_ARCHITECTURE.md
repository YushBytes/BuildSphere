# Frontend architecture

The single Next.js application retains the same-origin API proxy, session provider, workspace provider and TanStack Query cache. Home is task-oriented. The operational dashboard lives at /overview. Existing engineering routes stay reachable through Professional mode and the command palette.

Project features share `lib/api/endpoints.ts` and `lib/api/types.ts`. Components provide Copilot, onboarding, journey guidance, source previews and snapshot comparison. The /code and /learn routes consume the same analysis identifiers as X-Ray.

Three.js is lazy-loaded through the X-Ray scene component. Instanced meshes render bounded input. Controls render on demand, and teardown disposes geometry, materials, controls, observers and the renderer. The graph and table remain available for keyboard access and limited graphics support.

Copilot generation runs through the existing Boom worker and metered provider boundary. Workflow input contains the turn identifier. The worker reconstructs authorized source evidence, rechecks membership, and commits its answer only while it holds the task lease. A completion hook settles interrupted or failed pending turns. A typed read-only graph-search plan can locate evidence when no source is selected. The model cannot choose a project, filesystem path or executable tool.

Source windows use a lazy-loaded CodeMirror 6 editor with editing disabled at both state and view layers. Language support loads for Python, JavaScript/TypeScript, SQL, JSON and Markdown. Other languages remain readable as plain text. File and line URL parameters drive source navigation.

Private Copilot streaming uses cumulative SSE snapshots and keeps polling as fallback. The Gemini adapter follows the supported generate_content_stream entry point documented in the [official Google Gen AI SDK](https://googleapis.github.io/python-genai/#generate-content-synchronous-streaming). Stream transport never starts provider work. Only the worker does that, through one metered reservation per stream. Complete paragraphs are credential-screened before publication.
