# Frontend replacement implementation plan

Baseline is tracked commit `3eacfe7c89b823427d1519af472e43908130d375`; no tracked user changes were present. Keep the current frontend in that Git checkpoint until each area has a replacement. Preserve untracked `web/AGENTS.md` and `tests/test_parser.py`; never execute or modify the latter. No branch switch/reset or unscoped staging.

## Design direction

BuildSphere is a high-density engineering console, not a marketing site. Use a restrained deep graphite default, a complete warm-white light theme, crisp neutral borders, readable type, one blue action color, semantic status colors, compact but generous row spacing, and product UI as the visual subject. Use grouped navigation and project context inspired by dashboard references, Linear's clear hierarchy, Vercel's operational status/log treatment, and shadcn primitives. Preserve BuildSphere's own identity; do not import Clerk, billing, or a starter's app architecture. No invented analytics, chart counts, customer stories, or deployment state. Motion is short and reduced-motion aware; no scroll spectacle.

## Sequence

1. **Audit and contract freeze:** completed in `FRONTEND_AUDIT.md` and `FEATURE_API_MATRIX.md`; preserve the server proxy, session cookie, existing route surface, actual API schemas and all approval hashes.
2. **Shell and design system:** refresh global tokens, typography, focus, theme, grouped navigation, workspace/project context, top bar, mobile navigation, page header and shared primitives. Keep server/client boundaries lean.
3. **Page family redesign:** dashboard and projects; Intelligence and repository/X-Ray; workflows and agents; sandbox and quality; recovery and delivery; Bench, approvals, activity, readiness, settings. Retain working data hooks and mutation pathways. Add detail panels only from confirmed backend contracts.
4. **API coverage completion:** consume selected existing routes (workspace usage and budget editing; graph stats/traversal; secret-provider-aware project secret metadata/lifecycle). Other uncovered quality/recovery/delivery evidence/history routes remain explicitly documented as deferred. Show intentionally unavailable items with concrete reasons. No backend changes.
5. **Verification and docs:** update Vitest and Playwright for real controls and critical journeys, strict type/lint, production build, bundle-secret scan, visual desktop/mobile review and screenshots. Refresh frontend guides and limitations. Never claim unrun checks or external integrations as verified.

## Completion gates

- All current routes and feature actions are represented or explicitly marked unavailable.
- Every visible control has a real navigation/mutation or a reasoned unavailable state.
- Keyboard, focus, status semantics, responsive views and reduced motion are checked.
- API key stays server-only; exact-hash confirmations and backend authorization remain intact.
- `npm run lint`, `npm run typecheck`, `npm test`, `npm run build`, bundle scan and Playwright are executed and reported accurately. Do not run `tests/test_parser.py`.
- Screenshots and final docs reflect the implemented UI, not mockups.
