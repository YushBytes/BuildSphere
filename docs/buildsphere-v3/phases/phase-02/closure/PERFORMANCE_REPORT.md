# Graphics performance and stability closure

Windows, Edge 158.0.4370.61. The regression run explicitly uses SwiftShader. Native hardware samples use ANGLE AMD Radeon Graphics Direct3D11. Measurements are browser frame intervals during camera activity, with short sample sizes and ordinary scheduling noise.

## Matched real repository workload

40 entities, same controlled source archive. These rows compare each profile before and after at DPR 1, rather than comparing different profile caps as equivalent workloads.

| Profile | Before triangles | After triangles | Before p95 ms | After p50 / p95 / p99 ms | Draw calls |
|---|---:|---:|---:|---|---:|
| cinematic | 4630 | 5614 | 66.5 | 16.7 / 66.6 / 66.7 | 16 |
| balanced | 938 | 2678 | 66.7 | 16.7 / 66.7 / 199.9 | 12 |
| compatibility | 598 | 1430 | 16.7 | 16.7 / 16.8 / 50.0 | 10 |

First-scene flow including version selection took 2140 ms. Concurrent local inference measured p50/p95/p99 16.7/100.0/100.0 ms. Software rendering tail latency remains above the 60 FPS target. Richer materials and separate path batches carry real costs. Compatibility and list navigation remain explicit alternatives.

## Larger synthetic graph

185 entities and 184 input edges. Different profile caps are disclosed, so these are workload-specific results.

| Profile | Visible entities | Triangles | Calls | p50 / p95 ms |
|---|---:|---:|---:|---|
| cinematic | 185 | 5978 | 8 | 16.7 / 66.7 |
| balanced | 140 | 5074 | 8 | 16.7 / 66.6 |
| compatibility | 80 | 2666 | 6 | 16.7 / 16.7 |

## Physical GPU and high DPI

120 frame intervals per DPR, repeating camera focus/overview commands every 350 ms. Native AMD Radeon Direct3D11 reported DPR 1 and DPR 2.

| DPR | p50 / p95 / p99 ms |
|---|---|
| 1 | 16.7 / 16.8 / 17.3 |
| 2 | 16.7 / 16.8 / 17.3 |

## Sustained exercise

Duration 900.8 seconds, 150 cycles of profile changes, entity selection, camera motion and periodic snapshot switching. All samples retained one mounted canvas and one texture. Geometry counts ranged 8–15, with different counts expected for snapshot and profile. JS heap ranged 17.5–29.0 MiB and ended at 23.0 MiB. The run completed without browser errors. Renderer counts and a varying heap support bounded behavior in this exercise. They cannot establish driver-level GPU leak freedom.

The stress run also included separate screenshot/recording and native GPU probes during part of its duration, which may affect scheduling and shared-resource contention. Peak VRAM and OS GPU allocations were unavailable. Synthetic large-graph p99 was not recorded.

[Browser data](browser.json) · [Hardware data](hardware-dpi.json) · [Cycle history](sustained-progress.json)
