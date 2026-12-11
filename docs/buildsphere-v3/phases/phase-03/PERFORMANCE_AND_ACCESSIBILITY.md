# Performance and accessibility observations

Captured 2026-12-11T05:15:08.234076+00:00 using native headless Edge 158.0.4370.61 on Windows. A production Next build, real API/worker, isolated SQLite, local HTTPS reverse proxy and the existing local Qwen model were used. Only the local signed OIDC test issuer was controlled. Local self-signed TLS was trusted for the test context; production Secure cookies remained enabled.

| Single local browser observation | Value |
|---|---|
| Landing DOM loaded | 554 ms |
| Hero graphics ready | 1248 ms |
| Buffered LCP observation | 1728 ms |
| Buffered CLS observation | 0.00010398582175925927 |
| Long tasks observed | 3 |
| Encoded JavaScript transfer observed | 442125 bytes |
| Desktop/mobile scoped axe violations | 0 / 0 |

These are one local browser's PerformanceObserver observations, not Lighthouse scores, field Web Vitals, percentile results or frame-rate guarantees. Long tasks were observed and are disclosed. Phase 2 software-renderer and device limits remain applicable. Dedicated hardware-GPU/low-end-device and field performance remain future deployment checks.

Landing, registration, sign-in and verified onboarding were captured at 1920x1080, 1440x900, 1366x768, 1024x768, 768x1024 and 390x844. No horizontal overflow was detected. Mobile menu, keyboard provider entry, reduced-motion mode and unavailable-WebGL accessible list were exercised. Four additional desktop/mobile regressions verified configured sign-in and contrast at multiple animation positions in both themes; all passed. The public identity palette remains intentionally consistent across those theme preferences.

Hero/full scene reuse demand-driven Three.js with existing disposal and quality profiles. The full demo is loaded on explicit opening, hero imports dynamically, no anonymous AI runs, and route change confirmed the graphics canvas was removed. Authentication imports no renderer. The entrance transition moves content without fading text, preserving contrast throughout. No new graphics dependencies or perpetual rendering loop were added.

Scoped axe checks and keyboard/browser observation are useful coverage, not exhaustive screen-reader certification. The six-size onboarding captures complement actual profile submission, validation and private namespace tests. See [raw observations](evidence/browser.json) and [screenshots](SCREENSHOT_INDEX.md).
