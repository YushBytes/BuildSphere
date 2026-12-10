# Hardware and local AI feasibility

Current correction follow-up: [installed local model inventory](LOCAL_AI_MODEL_INVENTORY.md) records all four exact installed digests, sizes, quantization, advertised context/capabilities and stored generation parameters, current free disk, measured logical model storage, packaged backend files, unverified RX 5500M acceleration, unavailable Docker engine and the planning-only Phase 1 evaluation method. Values below remain the original audit observations; do not silently replace them with newer point-in-time measurements.

Read-only observations on 2026-12-10; no device identifiers collected. Restricted-shell CIM initially denied access; authorized read-only inspection outside that shell succeeded.

| Resource | Observed value | Interpretation / limit |
|---|---|---|
| OS | Windows 11 Home Single Language, 10.0.26300 | Windows-specific process/filesystem behavior must be tested |
| CPU | AMD Ryzen 5 5600H, 6 cores / 12 logical processors | CPU inference and analysis compete; no throughput benchmark |
| Memory | 16,091,096 KiB visible (~15.35 GiB); 6,675,420 KiB free (~6.37 GiB) at inspection | One point-in-time measurement, not an allocation guarantee |
| Integrated GPU | AMD Radeon Graphics; reported AdapterRAM 512 MiB | Shared-memory budget not separately verified |
| Discrete GPU | Radeon RX 5500M; CIM reports 4,278,190,080 bytes (~3.98 GiB) | AdapterRAM is a reported value, not an independently probed usable VRAM budget |
| Drivers | iGPU 31.0.21925.1001; dGPU 32.0.21045.29003 | No driver changes; AMD inference compatibility unverified |
| Storage | C: ~18.18 GB free of ~510 GB visible at inspection | Tight for model downloads, containers, source/evidence/replay storage; do not install large models |
| Node / npm / Git | v24.18.1 / 11.16.0 / 2.51.0.windows.1 | Meets manifest Node minimum; CI also uses Node 22 in live stack |
| Python | `.venv` 3.12.10; `venv` 3.14.6; default Python313 path; protected `.venv312` has pinned toolchain | Use existing 3.12 environment with bytecode disabled; no environment rebuild |
| Docker / WSL | Docker CLI exists, Linux engine pipe unavailable; WSL lists docker-desktop only | No live local sandbox/Compose/PostgreSQL verification; do not start unrelated services |
| Browsers | Installed Edge and Chrome; bundled Playwright Chromium absent | Existing Edge used for alternative browser checks; see baseline |
| Ollama models | qwen3.5:4b 3.3 GB; mistral:latest 4.4 GB; llava:latest 4.7 GB; llama3:latest 4.7 GB | Existing availability only; no inference/quality benchmark |

Installed Qwen metadata: 4.2B parameters, Q4_K_M, advertised context 262144, completion/vision/tools/thinking capabilities. This is tool-reported metadata, not measured application compatibility. A projector adds memory. Disk model size excludes runtime allocations and KV cache. No model was loaded/downloaded or asked to perform inference.

## Proposed resource strategy — estimates, not measured performance

Begin Phase 1 evaluation with one quantized ~4B local text model, short retrieved contexts and CPU fallback. Do not assume this AMD GPU supports the chosen runtime or that a 3.3 GB model fits into ~4 GB VRAM with graphics, cache and projector. Keep rendering and inference budgets separate; prefer sequential model use and CPU speech candidates until measured. Start one analysis/inference job at a time; queue previews/browser workloads and expose cancel/resume/backpressure.

Reserve substantial RAM for Windows, browser, Next/API, database and workers. Unload idle models; cap context/batches; pause lower-priority jobs; measure peak memory and latency before increasing concurrency. Use dynamic scene resolution, bounded graph nodes, instancing/culling/LOD and 2D fallback. No FPS or inference latency is promised. The combined all-features workload has not been shown feasible on this machine.

Use quotas and retention for source snapshots, replay screenshots, logs, model caches and temporary builds; never purge user data automatically. Check disk space before execution. Browser WebGL/WebGPU probes describe the tested browser adapter only, not guaranteed physical GPU performance; exact results appear in [baseline](BASELINE_TEST_REPORT.md). Model/voice licensing must be pinned before adoption.

## Browser capability observation

Final headless installed Edge reported WebGL2 available, navigator.gpu available and a WebGPU adapter returned; WebGL renderer string was “WebKit WebGL.” The actual Three.js view rendered. This probe does not identify the physical adapter or establish hardware acceleration, VRAM residency, 60 FPS or concurrent local AI performance. The code-city view uses SVG projection. No GPU stress test was run.
