# Renderer architecture

The existing Three.js lifecycle remains the sole WebGL owner. Instanced glyphs encode semantic kinds, directed patterned paths encode stored relationship kinds, and separate derived aggregate edges retain inspectable backing counts. X-Ray supplies different hierarchical/spatial layouts instead of copying the Understand Source scene composition.

Optional node and district Y positions extend the shared layout contract without changing Phase 6 defaults. Framing bounds include vertical layers. Geometry identity includes position and finding indicators so actual scope changes replace GPU buffers; selection-only changes reuse the layer. The renderer owns pointer picking, orbit/pan/zoom, 320 ms focus transitions, source labels, quality-specific DPR, visibility suspension and reduced-motion behavior.

Resource release disposes layer instance meshes, owned geometries/materials, paths and labels. Full teardown disconnects ResizeObserver, OrbitControls, pointer/context/visibility listeners and animation frames, disposes floor and renderer, and removes the canvas. Context loss yields a structured list; “Restore spatial view” mounts a fresh owned renderer rather than pretending a lost context recovered itself.

CPU render-callback time is instrumented separately from animation-frame intervals. Diagnostics expose draw calls, triangles, DPR, geometry and texture counts. These are not GPU completion timings. JavaScript heap and canvas counts alone do not establish absence of every driver leak.

No R3F, Drei, GSAP, Motion or postprocessing package was installed: existing Three.js already supplies the required interactions without overlapping ownership. Existing package licenses and installed versions remain authoritative; the project does not introduce paid graphics dependencies.
