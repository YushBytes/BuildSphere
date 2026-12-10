# Frontend audit

Manifests pin Next 16.5.0, React/React DOM 19.3.1, TypeScript 5.9.3, Tailwind 4.3.5, React Query 5.108.5, Three 0.187.0 and CodeMirror packages. 35 app pages exist. `web/src/components/shell/nav.ts` defines 7 global destinations and 16 project sections: these are not the approved seven V3 project destinations.

`web/src/app/(app)/page.tsx` provides a project picker, Copilot, archive attachment, evidence and engineering actions. It depends on `useWorkspace` and explicitly offers workspace creation. The onboarding route exposes development identity/workspace configuration; production uses configured OIDC. `web/src/lib/server/identity.ts` holds session logic; the catch-all API proxy keeps the service key on the server. Typed endpoint contracts and React Query hooks exist in `web/src/lib/api` and `hooks.ts`. Loading/error/query states and reusable semantic primitives are available.

Source exploration is read-only CodeMirror/excerpt-driven; Three scenes/code-city, graph tables, relationship/source/snapshot comparisons, local learning progress and durable Copilot/private history are useful V2 infrastructure. Graphs derive from source evidence, but current modes, clustering, camera/narration coordination and language support do not fulfill the V3 specification. No real voice pipeline or audio-reactive guide is implemented. `web/next.config.ts` disables microphones through Permissions-Policy, a concrete Phase 9 integration prerequisite.

Reuse server identity/proxy, query/error states, typed clients, source rendering, selected accessibility utilities and scene disposal/selection patterns after tests. Replace public entry, compulsory workspace experience, administrative navigation and standalone Intelligence/Recovery/Delivery UX. V3 requires four objective inputs, account-level library, exact project/version context and seven project destinations. No frontend redesign occurred in this audit.

Vitest uses fixtures captured from backend contracts; these test shape integration but do not establish live service behavior. The default Playwright suite intercepts `/api/bs/**` using captured data and development identity; the separate live suite expects a Compose stack. For current outcomes, see [baseline](BASELINE_TEST_REPORT.md) and [actual screenshot index](SCREENSHOT_INDEX.md). Screenshots in legacy directories are historical, not new Phase 0 evidence.

Performance concerns are provisional: wide administrative scope, large graphs, CodeMirror/Three bundles, scene resources and concurrent local inference require measured budgets. The client secret scan passed on the newly built output (74 assets). Keyboard/mobile/a11y outcomes must be read from actual browser evidence; automated axe checks do not establish full accessibility compliance. Current error handling can expose development setup concepts that V3 must remove from normal user flows.

## Final observed behavior

Actual owned local routes `/`, `/projects`, repository, code and X-Ray loaded with HTTP 200; 43 backend proxy responses were observed with no page exceptions. Eight sanitized screenshots show desktop/mobile home, projects, repository, code, X-Ray graph, Three.js interactive view and SVG projected code city. The latter sizes actual files logarithmically by bytes (`code-city.tsx`), not inferred business importance. Visual inspection confirmed the conspicuous unverified-development-identity banner and dense legacy navigation. These screenshots support reuse assessment, not V3 visual approval or production authentication.

Selected fixture E2E passed 13 cases and skipped one mobile keyboard case. Real backend runtime and fixture results remain separate. The production-start warning about standalone entrypoints remains an operational follow-up. No landing-page rebuild, graphic component or UX change was made.

## Frontend policy addendum

The owner subsequently approved the mandatory [Frontend Quality Standard](../../FRONTEND_QUALITY_STANDARD.md) for Phases 0–17. The [dedicated skill and graphics audit](FRONTEND_QUALITY_AUDIT.md) records available versus actually used skills, current instancing/rendering/motion/cleanup mechanisms, exact vendored React Bits license wording and missing visual/performance evidence. No new frontend implementation or browser/performance pass is claimed by that documentation-only addendum.
