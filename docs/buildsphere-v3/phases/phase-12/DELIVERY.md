# Phase 12 Backend Testing Lab

Implementation in progress from `8c461fdcc8d71cb288667589da95feeb319e4f6b`, on `feature/buildsphere-v3` only. Phase 11 is eligible for conditional development acceptance; owner approval and all inherited gates remain open. Phase 13 is not authorized.

## Design research and skill record

Research preceded frontend implementation. The approved Manrope/graphite/teal design system stays coherent. The original layout is a request pathway workspace: a discovery rail, measured request-to-contract lanes, and a contextual evidence inspector. Animated connectors indicate actual active execution only; reduced motion removes them. No invented database nodes, internal spans or decorative 3D.

| Reference reviewed | Feature-relevant decision |
|---|---|
| [Linear](https://linear.app/) | Workbench hierarchy and contextual detail; use selection to focus one measured request. |
| [CodeCharta](https://codecharta.com/) | Relationships need source evidence; distinguish source file/endpoint associations from runtime traces. |
| [Lusion](https://lusion.co/) | Strong focal composition; the request pathway is the focal surface rather than ornamental scenery. |
| [Spline](https://spline.design/) | Interactive state feedback informs selected pathway emphasis; no spatial objects without real semantic value. |
| [Awwwards](https://www.awwwards.com/) | Fetch unavailable during this phase; no successful new review or copied design claimed. |
| [React Bits](https://reactbits.dev/), [Aceternity](https://ui.aceternity.com/), [Magic UI](https://magicui.design/) | Reviewed interaction/effect catalogs; no effect justified installing overlapping libraries. |
| [Motion accessibility](https://motion.dev/docs/react-accessibility), [GSAP](https://gsap.com/) | Purposeful execution-state connectors, keyboard controls and reduced-motion CSS suffice. |
| [Three.js](https://threejs.org/), [R3F performance](https://r3f.docs.pmnd.rs/advanced/scaling-performance) | Existing rendering infrastructure evaluated; 2D measured HTTP pathways need no GPU scene. |
| 21st API-workflow search | Returned marketing workflow components; rejected as unsuitable for a functional test workspace. No code or assets reused. |

Installed `frontend-design` and `security-and-hardening` instructions were read and applied; installed Next.js client-boundary guidance was read. Available accessibility-engineering, browser-testing-with-devtools, performance-optimization, frontend-ui-engineering and imagegen skills were audited from the session catalog; do not equate availability with use. Existing Playwright/axe provide browser verification. No image generation is needed. All references are inspiration, with no proprietary assets copied.

The new JSON Schema validator is jsonschema 4.26.0 (MIT, Python 3.12 compatible, maintained release reviewed on [PyPI](https://pypi.org/project/jsonschema/)). The supported schema subset excludes executable regex patterns, remote/cyclic references and combinatorial schemas. Existing HTTP, static analyzers, gVisor, managed secrets, artifact registry and Ollama are reused. Schemathesis/Hypothesis/Locust were evaluated as broader fuzz/load stacks; adding them would overlap the bounded reviewed scenarios and sequential controlled load runner used here. No paid service is required.

## Verification and release boundaries

Actual verification is in progress; no unrun criterion is passed. The product owner explicitly authorized isolated private previews and controlled API environments, and authorized no external API. External API verification remains a mandatory pending release gate. Production authentication/provider, privacy/erasure, native licensing, human accessibility and deployment-host security gates remain unchanged.

## Frontend acceptance

The [permanent frontend quality standard](../../FRONTEND_QUALITY_STANDARD.md) applies.

- [ ] Actual discovery, reviewed scenarios, success/failure and request inspection.
- [ ] Actual private-preview authentication, ownership, persistence and contract evidence.
- [ ] Regression, bounded load, cancellation and cleanup.
- [ ] Real local AI proposal and evidence-cited diagnostics.
- [ ] Desktop/mobile interactions, focus, reduced motion, axe and overflow checks.
- [ ] Three to five essential runtime screenshots inspected.
- [ ] Exact final remote commit and seven hosted jobs verified.
- [ ] Product-owner visual and functional approval.
