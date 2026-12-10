# Existing local AI models and hardware follow-up

Read-only observation on 2026-12-10; Ollama **0.40.21**. Source: local `http://127.0.0.1:11434/api/tags` and `/api/show`, installed backend file names, logical model-file lengths, free disk and Docker version probe. [Sanitized metadata](evidence/local-ai-followup.json) records exact values. No new model was downloaded, no model was loaded, no inference/expensive benchmark ran, no acceleration setting changed and no existing service was restarted. `ollama ps` was empty.

## Installed model versions and configuration

Tags such as `latest` are mutable names, not immutable version numbers. The full manifest digest below is the recorded installed version identity; do not silently substitute a later pull under the same tag. Context/capability fields are reported metadata, not tested application support, a usable memory budget or measured model quality.

| Installed tag | Exact manifest digest / installed version | Reported bytes | Parameters / quantization | Family / reported runner | Advertised context | Reported capabilities |
|---|---|---:|---|---|---:|---|
| `qwen3.5:4b` | `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04` | 3,324,173,934 | 4.2B / Q4_K_M | qwen35 / llamacpp | 262,144 | completion, vision, tools, thinking |
| `mistral:latest` | `6577803aa9a036369e481d648a2baebb381ebc6e897f2bb9a766a2aa7bfbc1cf` | 4,372,824,384 | 7.2B / Q4_K_M | llama / ggml | 32,768 | completion, tools |
| `llava:latest` | `8dd30f6b0cb19f555f2c7a7ebda861449ea2cc76bf1f44e262931f45fc81d081` | 4,733,363,377 | 7B / Q4_0 | llama / ggml | 32,768 | completion, vision |
| `llama3:latest` | `365c0bd3c000a25d28ddbf732fe1c6add414de7275464c4e4d1c3b5fcb5d8ad1` | 4,661,224,676 | 8.0B / Q4_0 | llama / ggml | 8,192 | completion |

Rounded CLI sizes: Qwen 3.3 GB, Mistral 4.4 GB, LLaVA 4.7 GB, Llama 3 4.7 GB. All four are GGUF. LLaVA includes vision/projector support; model file size excludes runtime allocations and context caches. The public model tag does not prove the provenance/license of every installed asset; pin and review actual weights/code/voice assets before future adoption.

| Model | Available stored generation configuration |
|---|---|
| qwen3.5:4b | presence_penalty 1.5; temperature 1; top_k 20; top_p 0.95 |
| mistral:latest | stop `[INST]`; stop `[/INST]` |
| llava:latest | stop `[INST]`; stop `[/INST]` |
| llama3:latest | num_keep 24; stops `<|start_header_id|>`, `<|end_header_id|>`, `<|eot_id|>` |

Unlisted settings were not returned as explicit model parameters; do not invent defaults. Evidence also records architecture, layer/context dimensions, parameter counts, model modification times and other returned metadata. No custom system prompts or user conversations were read or included.

## Disk and existing model storage

- C: free at inventory: **17,638,330,368 bytes** (~17.64 GB / 16.43 GiB).
- Existing `%USERPROFILE%/.ollama/models`: **17,091,597,065 bytes** (~17.09 GB / 15.92 GiB) across 33 files.
- Blob files alone: **17,091,576,543 bytes**. Shared physical file entries were counted once; no model blobs were read, copied or deleted.

These are logical file lengths, not allocated-on-disk/compression/dedup measurements. Tag-size sums are not a reliable physical-storage inventory. Free disk is a point-in-time observation and can change during ordinary use. No cleanup or model removal was authorized or performed.

## Packaged acceleration versus verified acceleration

Installed Ollama has CPU backend DLL variants plus `cuda_v12`, `cuda_v13`, `rocm_v7_1` and `vulkan` directories under its local `lib/ollama` installation. This establishes **packaged candidate backends only**. It does not establish driver compatibility, device discovery, model offload, active backend selection or sustained acceleration on the AMD Radeon RX 5500M.

**RX 5500M acceleration: UNVERIFIED** for ROCm/HIP, Vulkan or any other inference backend. CPU execution is also not benchmarked in this follow-up. No model was loaded to test backend selection. Existing WebGL/WebGPU browser observations concern browser rendering, not Ollama inference support. Do not assume that installed ROCm/Vulkan files or the GPU's name establish usable model acceleration. Do not change drivers, environment flags or system security to manufacture a successful result.

Docker CLI is present, but the Docker Desktop Linux engine named pipe was unavailable when probed. No local daemon was started and no unrelated process was stopped. Local Docker/Compose/preview verification remains blocked; GitHub-hosted Linux CI is a distinct environment and does not resolve this host limitation.

## Recommended Phase 1 evaluation methodology — future work only

After owner approval and a phase-specific prompt, first freeze an evaluation corpus with actual source spans, expected structured outputs, ownership/version rejection cases, prompt-injection attempts and abstention cases. Pin model digest, quantization, Ollama/runtime version, context, sampling settings, prompt/retrieval version, hardware, workload and evaluator hash. Review exact asset licenses first.

Start with one bounded quantized ~4B local text candidate and short deterministic retrieval contexts, at concurrency one. Explicitly record the active runtime/device/offload evidence before calling a run GPU-accelerated. Compare bounded CPU and supported GPU paths only when safely available; no assumed AMD backend. Measure cold/warm latency, output correctness/grounding, JSON/action validity, abstention, memory/VRAM, cancellation and timeout behavior. Set quality/latency/resource thresholds with the owner before declaring suitability.

Measure subsequent contention with graphics, speech, browser and preview workloads before increasing concurrency. Schedule/unload/backpressure rather than substituting a generic dashboard for premium graphics. Keep cloud providers opt-in and never silently fall back to paid APIs. No Phase 1 provider, scheduler, model evaluation or product feature was implemented here. Historical local full-suite **1055 passed / 3 failed / 9 skipped** and scripted Bench **29/31** remain unchanged and are not model-quality evidence.
