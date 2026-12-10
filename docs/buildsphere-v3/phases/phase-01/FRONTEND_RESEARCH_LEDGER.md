# Frontend research ledger

Research used the Phase 1 brief’s map-and-inspector direction. No reference code or assets were copied and no graphics package was added.

| Reference | Technique considered and decision |
| --- | --- |
| [Lusion projects](https://lusion.co/projects/) | Evaluate a single focal object and restrained lighting as a visual hierarchy. Use a local effect on the selected real node. |
| [Spline](https://spline.design) | Evaluate object-level interaction. Keep selection authored as native React controls. The linked events documentation did not load. |
| [CodeCharta](https://codecharta.com/) | Keep topology grounded in repository data and switch perspective through selection. Use relative source relationships instead of invented scale. |
| [Linear](https://linear.app/) | Evaluate adjacent contextual detail and typographic hierarchy. Use a source inspector alongside the selected node. |
| [Awwwards](https://www.awwwards.com/) | Review the site gallery for focused composition. Continuous scroll-led effects conflict with source reading. |
| [React Bits Animated Content](https://reactbits.dev/animations/animated-content) | Use brief movement on intentional selection. Avoid scroll or opacity effects on important text. |
| [Aceternity Focus Cards](https://ui.aceternity.com/components/focus-cards) | Highlight the focal entity with border and depth. Keep adjacent text readable without blur. |
| [Magic UI Animated Beam](https://magicui.design/docs/components/animated-beam) | Draw connectors only for actual relationships. Use static connectors because no runtime traffic is observed. |
| [Motion accessibility](https://motion.dev/docs/react-accessibility) | Respect the user's motion preference. CSS transitions meet the current needs. |
| [GSAP matchMedia](https://gsap.com/docs/v3/GSAP/gsap.matchMedia/) | Verification interstitial prevented direct review. A timeline engine is unnecessary for one selection transition. |
| [Three.js](https://threejs.org/) | Reviewed existing in-repository Three/WebGL scene code. GPU rendering is deferred for this small map. |
| [React Three Fiber performance](https://r3f.docs.pmnd.rs/advanced/scaling-performance) | Consider on-demand rendering and limited draw calls. The DOM version already sleeps when idle. |
| [Open-source CodeCharta](https://github.com/MaibornWolff/codecharta) | Referenced the repository for interactive code-map context. No dependency or source adoption. |
