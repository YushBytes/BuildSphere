# Performance and accessibility

Measured on 11 December 2026 using Windows 11, SQLite 3.49.1 and headless Microsoft Edge 158.0.4370.61. The production Next.js build used explicitly enabled, prominently labeled unverified local identity. The real API, SQLite and import worker processed disposable review records. This is local development evidence, not production field telemetry.

## Database and payload measurements

Three service-level observations per scenario, page size 12. Synthetic benchmark records are confined to a disposable database. Counts include the portfolio projection queries, not authentication/rate-limit dependencies. [Raw measurements](evidence/performance.json).

| Projects | SQL queries per call | Observed service ms | JSON bytes |
|---:|---:|---|---:|
| 0 | 6 | 68.570 / 28.961 / 31.251 | 123 |
| 12 | 7 | 44.273 / 33.309 / 24.799 | 6864 |
| 120 | 7 | 106.847 / 24.533 / 26.316 | 6890 |
| 1000 | 7 | 65.302 / 49.376 / 55.249 | 7243 |

The populated scenarios use the same bounded query count. An independent 81-project regression asserts at most ten queries. Search, filtering, sorting and pagination execute in SQL; directory previews batch actual paths. This establishes bounded retrieval and avoids per-project API fan-out. It does not establish indexed-search performance at millions of rows or production latency percentiles.

## Browser observations and correction

The final runtime recorded initial homepage CLS 0.00289165, observed LCP 220 ms, zero observed long tasks and 219,479 encoded script bytes at the measurement point. Five same-origin portfolio/BFF calls measured 93, 88, 76, 78 and 64 ms with 12,602-byte bodies for the populated review workspace. These are individual local observations, not Lighthouse scores or percentile claims. Browser caching, local services and concurrent machine work affect them. [Raw browser observations](evidence/browser.json).

The initial run recorded CLS about 0.367. PerformanceObserver attributed almost all of it to the small centered identity-loading wrapper expanding into the full application. The loading wrapper now reserves the full viewport; remaining measured shifts come from header selectors resolving authorized workspace/project data. No animation or contrast threshold was removed to obtain the improvement.

The homepage creates zero canvas elements. Bounded native SVG source inventory avoids per-project WebGL, postprocessing or continuous GPU loops. Contextual AI/evidence/archive tools load on explicit disclosure. The full Observatory remains the existing demand-driven renderer; the runtime verified nonzero draw calls and functional source selection. No new FPS, GPU-memory or universal device target is claimed. Existing Phase 2 graphics evidence remains the reference for the renderer's broader budgets.

## Responsive and accessible behavior

The runtime captured 1920×1080, 1440×900, 1366×768, 1024×768, 768×1024 and 390×844. No document horizontal overflow was observed at any size. Project search works on mobile; navigation traps focus while open, Escape closes it and restores focus to its opener. Existing desktop keyboard skip-link/navigation regression passed. Forms use associated labels, destructive actions use the existing confirmation dialog, and state labels do not rely on color alone.

Actual runtime axe scans using WCAG 2 A/AA, 2.1 AA and 2.2 AA tags reported zero violations on the populated desktop homepage and mobile search state. The full fixture browser regression also retains its accessibility assertions, including sign-in contrast in both themes. This is automated and inspected evidence, not a claim of exhaustive manual screen-reader conformance.

Reduced-motion screenshots and unavailable-WebGL source-list fallback were captured. There is no automatic microphone activation. Existing unverified-development identity warnings remain visible and readable. The workspace header no longer sticks over scrolled project controls, correcting an observed mobile target-size obstruction. Product-owner visual approval remains outstanding.
