# BuildSphere interface refresh

Software / engineering workspace. Primary action: ask a project question or open the relevant engineering tool.

## Design decisions

Replace the old blue-black treatment with forest charcoal and warm ivory themes. Use self-hosted Manrope for interface typography and the existing monospace stack for source and identifiers. The same semantic tokens drive home, project tools, dialogs, forms and navigation. Status colors remain meaningful; no invented health score, chart or analysis appears.

The home begins with the user's objective, a project selector and the composer. Saved conversations remain private and intact behind an explicit disclosure; pending responses and new submissions open it. Source evidence is taken from the latest ready analysis, with missing counts shown as unknown. Suggestions populate and focus the input; Ctrl/Command+Enter submits. The existing server authorization, UUID replay, metering, read-only action confirmation and safe Markdown remain unchanged.

The entry screen explains the product alongside identity selection. A rejected development identity can explicitly be reset to the local server configuration. This clears only the local development identity cookie through the existing session route; production OIDC behavior and backend authorization remain intact.

Voice: technical and direct; use actual project nouns and recorded evidence. No fabricated outcomes, testimonials, performance gains or automatic approval claims. Motion is limited to a brief header entrance, pointer/focus feedback and two-pixel action-card movement; reduced-motion preferences are respected. No decorative WebGL, new animation runtime or CDN script was introduced.

## Reference and asset provenance

- React Bits Spotlight Card: https://reactbits.dev/components/spotlight-card. Source and accompanying CSS retrieved from DavidHDev/react-bits on 9 December 2026. The source is retained under web/src/components/vendor/react-bits, including its MIT + Commons Clause license. One React compatibility adaptation moves settingsRef updates into the existing effect. The application sets low intensity, no ambient animation or flare, existing theme tokens, and no proximity wake-up.
- 21st.dev Prompt Composer: https://21st.dev/@arihantcodes_1f7b8c4d/components/prompt-composer. Fetched component/demo source through the connected catalog after comparing previews. Adapted composer hierarchy, input focus treatment, counter and send affordance to the existing metered Copilot; no unsupported model picker or attachment behavior was copied.
- 21st.dev Sidebar: https://21st.dev/@wensity/components/sidebar. Fetched source after preview comparison. Used its compact grouped-navigation and selected-surface structure as reference; retained the tested BuildSphere routing, permissions, command menu and mobile controls. No new Base UI, Framer Motion or Tabler dependency was needed.
- MotionSites: https://motionsites.ai/. Public reference for restrained composition and hierarchy. No paid template, background or restricted source was downloaded, and no account/subscription purchase was made.
- Manrope variable font: https://github.com/google/fonts/tree/main/ofl/manrope. Downloaded font and OFL license are self-hosted in web/public/fonts/manrope. No runtime third-party font request.

All selected assets are incorporated into BuildSphere as an application. No standalone component redistribution product was created. Existing dependencies and lockfile remain unchanged.

## Verification and readiness

Local validation and final exact-SHA CI results are recorded in the persistent handoff and draft PR. The browser suite includes explicit checks for collapsed saved history, suggestion focus, a single keyboard submission, real analysis counts and the unanalysed state, in addition to the existing desktop/mobile, accessibility, source/3D, learning, workflow and identity journeys. Visual review covers dark/light themes and desktop/tablet/mobile sizes using actual review data.

This produces a production build suitable for environment-specific release review. Production identity, secrets, provider budgets, database/runtime infrastructure and the previously disclosed product limits remain prerequisites. No deployment or merge is performed. Live AI remains disabled after the authorized two-request allowance; no further provider calls are made for this design work.

Local refresh validation: strict ESLint and TypeScript production build passed; all 94 frontend tests passed; full desktop/mobile browser suite passed 52 checks with two intentional skips. Six real-data viewport/theme combinations passed WCAG scans with no horizontal overflow; stale identity recovery succeeded against the actual API. The bundle scan passed across 74 assets with no server-only code or credential values. Existing backend behavior was unchanged; the full GitHub workflow must independently validate the pushed UI commit. The design skill's marketing-oriented gate initially reported 32 findings, including fullscreen-section and hero rules unsuitable for a persistent application shell. It is not claimed as passed; the visible focus-ring findings were corrected and remaining gate output is retained under ignored outputs/ui-refresh. Actual product accessibility and interaction checks remain enabled and pass.

## Independent design-gate outcome

GATE: OPEN 38 (rounds used up). No waivers were added. INTERFACE_DESIGN_GATE.json lists every recorded open consistency finding, its target and viewport. Marketing expectations include a fullscreen hero, one section per screen, a sales-category headline, decorative visuals for every section, repeated calls to action and a centered global .wrap. These do not describe this persistent engineering application. The checker also inspects expanded saved response content during its sweep. This output is disclosed rather than presented as a passing result.

The review did identify actionable application issues. A follow-up increases mobile account/navigation hit areas to at least 44px, gives the composer a visible associated label, normalizes saved Markdown headings beneath their question and adds explicit graph focus outlines. Browser regressions assert the mobile hit box, keyboard submission, heading level and unchanged accessibility checks. The checker was not edited or rerun beyond its three-round limit. Its recorded open count predates these final accessibility corrections. Production readiness still depends on the configured environment and personal review.

## Sign-in theme audit completion

The last hardcoded button foreground on the configured production sign-in screen was replaced with the shared accent-contrast token and a 44px minimum hit area. A browser regression checks dark and light sign-in states on desktop/mobile, preserves the real login URL and verifies development identity creation is absent. This is rendered configuration-state coverage; it does not claim a live OIDC provider was connected. The complete browser suite passed 54 checks with two intentional skips. Strict lint/type production build and the rebuilt non-root/read-only standalone image smoke passed. Incidental captures of unchanged pages were backed up under ignored outputs and restored to their committed versions. No further visual implementation changes are planned for this milestone; remaining work is exact-head CI, service verification and final handoff.
