# Runtime screenshot and walkthrough index

All files under `screenshots/` are actual local Edge captures over the real backend/source snapshots unless explicitly described as the baseline. Generated design exploration is confined to `concepts/` and is not runtime evidence. The final review captures include verified in-camera entity centers, no horizontal overflow, unclipped visible labels and a persistent development identity warning.

## Final review screens

| Viewport | Full interface | Focused scene |
|---|---|---|
| 1920×1080 | [Overview](screenshots/final-overview-1920x1080.png) | [Focused](screenshots/final-focused-1920x1080.png) |
| 1440×900 | [Overview](screenshots/final-overview-1440x900.png) | [Focused](screenshots/final-focused-1440x900.png) |
| 1366×768 | [Overview](screenshots/final-overview-1366x768.png) | [Focused](screenshots/final-focused-1366x768.png) |
| 1024×768 | [Overview](screenshots/final-overview-1024x768.png) | [Focused](screenshots/final-focused-1024x768.png) |
| 768×1024 | [Overview](screenshots/final-overview-768x1024.png) | [Focused](screenshots/final-focused-768x1024.png) |
| 390×844 | [Overview](screenshots/final-overview-390x844.png) | [Focused](screenshots/final-focused-390x844.png) |

## Functional evidence

| Capability | Actual capture |
|---|---|
| Real-project source anatomy | [Flask](screenshots/architecture-flask.png), [Express](screenshots/architecture-express.png), [Next Learn](screenshots/architecture-next-learn.png), [FastAPI](screenshots/architecture-fastapi.png) |
| Directory drill-down and source | [Hierarchy](screenshots/hierarchy-src.png), [source evidence](screenshots/source-evidence.png) |
| API, persistence, dependencies | [API](screenshots/lens-api.png), [data](screenshots/lens-persistence.png), [dependencies](screenshots/lens-dependencies.png) |
| Actual directed path | [Path](screenshots/final-directed-path.png), [focused](screenshots/final-directed-path-focused.png), [source evidence](screenshots/final-path-evidence.png) |
| No path / cycle / impact | [No path](screenshots/no-path.png), [cycle witness](screenshots/incoming-cycle.png), [potential static impact](screenshots/potential-static-impact.png) |
| Phase 6 context | [Context retained](screenshots/phase6-context-return.png) |
| Genuine local AI | [Final model answer](screenshots/final-local-ai.png), [generation](screenshots/local-ai-generating.png), [citation](screenshots/local-ai-citation.png), [durable cancellation](screenshots/local-ai-cancelled.png) |
| Real provider failure/unavailability | [Provider error](screenshots/local-ai-provider-failure.png), [source remains available](screenshots/local-ai-unavailable.png) |
| Larger stored graph | [Express source search](screenshots/large-project-search.png) |
| Immutable versions | [Original](screenshots/source-version-original.png), [updated](screenshots/source-version-updated.png) |
| Non-WebGL / recovery / touch | [Initial unavailability](screenshots/initial-webgl-unavailable.png), [fallback](screenshots/webgl-fallback.png), [recovery](screenshots/webgl-recovered.png), [actual touch source selection](screenshots/mobile-touch-source.png) |

Functional evaluation captures were taken during the implementation and are identified by [A–L runtime records](verification/browser-journeys.json). Final `final-*` captures reflect the corrected final review build. Earlier evaluated screens may precede its final camera/label/warning refinements; they are not relabeled as exact-delivery screenshots.

## Walkthroughs

- [Final corrected-build walkthrough](walkthroughs/final-phase07-walkthrough.mp4): source anatomy, focused canvas, actual directed path, genuine Qwen answer/citations, mobile layout and actual context recovery.
- [Actual A–H evaluation recording](walkthroughs/phase07-real-journeys.webm): includes the initial larger-project fixture check that was corrected in the follow-up; retained as an unedited execution record, not a polished synthetic demo.
- [Clean I–L follow-up](walkthroughs/phase07-real-journeys-final.webm): measured larger project, source versions, security and responsive/fallback checks.

The MP4 is a codec conversion of the actual browser recording, with no generated frames or simulated answers. [Walkthrough step timestamps](verification/final-walkthrough.json), [final viewport checks](verification/final-review.json), [mobile/fallback record](verification/mobile-fallback.json), and [before/after comparison](BEFORE_AFTER.md) make the evidence reviewable.

## Final scoped evidence checks

- [Actual aggregate backing edges](screenshots/final-aggregate-evidence.png): 148 stored CALLS relationships; 50 loaded on the first bounded page. Changing inventory scope clears the stale aggregate.
- [Actual static finding details](screenshots/final-static-finding-details.png): Flask `src/flask/cli.py`, two stored path findings, with non-color labels and actual finding details. [Native verification](verification/finding-browser.json).
