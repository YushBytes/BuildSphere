# Phase 9 — implementation and decisions

Status: Phase 9.1 engineering corrections verified for owner review; Phase 9 remains unaccepted pending human verification and owner approval. No Phase 10 implementation. Accepted baseline: `12335cee0230ecff866c854e144f7ab071896795`, local and remote verified. Main and V2 retain their recorded hashes. Protected `.taste-skill/`, `tests/test_parser.py`, `web/AGENTS.md` remain untouched.

## Phase 9.1 corrections to the verified candidate

Baseline `031039eee00e34532ae0162c155d6306e43cff42` and its seven-job CI remain the historical candidate, not the correction receipt. Source corrections are implemented in focused commits; final publication/CI is resolved separately after the final documentation commit.

Focused voice function retrieval now omits the unrelated generic import-header excerpt while retaining bounded actual graph neighbors and exact source spans. Legacy code study retains its previous context. Per-citation identifier hints prevent treating snippets from the same file as interchangeable. Voice generation no longer inherits conflicting legacy CodeDraft requirements for prose reading actions and 2–4 claims.

The model selects a structured reading action, source identifier and citations. The server verifies that the identifier occurs in its actual cited source and renders a labeled application instruction. This is navigation guidance, not model-authored factual prose or repair of a rejected answer. Arbitrary prose/action fields are rejected. Independent factual claim, scope, path, observation, source withholding, injection and directed-CALLS checks remain in place. Final prompt/schema **22** places the selected subject and citations before generated claim text; their presence does not authorize otherwise unsupported prose. Original saved explanations keep their previous origin label.

The speech adapter retains one lazy native STT and TTS model per process. A counterbalanced exact-text experiment justified a TTS cap of four threads, scaled down on smaller hosts; STT remains two and the combined inference slot remains one. A private memory-only generated-audio cache has fixed 120-second retention, 16 entries and an 8 MiB total cap, with account/project/run/version/analysis/segment identity. Every hit still checks current owned source and pinned runtime, and checks source again before delivery. Raw microphone audio remains unretained. See the updated [security and distribution record](SECURITY_AND_PRIVACY.md).

The observed quick-Replay failure came from a new prefetch racing old native work after Stop. Only the specifically typed native-busy response is retried: up to six abortable waits totaling 7.75 seconds. Supersession/closure removes retry listeners and timers; general rate limits, source conflicts and authorization failures are not retried. Provider failure still leaves verified text readable. Native inference preemption remains unimplemented and unadvertised. Playback generation tokens, cleanup and server-derived navigation contracts are preserved.

Additional installed debugging/error-recovery and performance-optimization instructions were applied to preserve failed attempts, isolate context/schema/interpretation failures, profile before optimization and retain measured counterexamples. Existing frontend, security, accessibility, Next route-handler and browser-verification guidance was reused; no new skill, provider, model, asset or paid service was installed. [Evaluation](EVALUATION.md), [current acceptance/manual checklist](ACCEPTANCE.md) and [new evidence](EVIDENCE.md) record the bounded results.

## Authoritative scope

The roadmap's Phase 9 corresponds to master **Part 6, AI Voice Project Guide**, not master Part 9 (User Testing Lab). Implement the complete voice tutor, validated visual navigation, real audio-reactive 3D orb, explicit recording, text fallback, local STT/TTS, source-scoped follow-up/depth, interrupt/pause/resume/replay, privacy and measured evidence. Reuse existing Copilot host, source explanation jobs, authorization, evidence/caches, Code Explorer and X-Ray. Preserve exactly Product, Journey and Architecture modes. No source execution/modification or external side effects.

## Architecture direction

Microphone with explicit bounded turn boundary → mono PCM/WAV → local STT → reviewable question → existing source/graph retrieval and local Qwen workflow → structured validation → validated claim segments → local TTS → playback-bound evidence/navigation cues. Provisional model tokens must never be spoken or executed. Audio remains in memory, no default raw-audio retention. Shared inference/provider interfaces remain modular; no parallel model service or general-purpose IDE.

Use true provider streaming to measure first token, while holding source-specific speech until validation. Derive navigation only from authorized immutable evidence and supported topic/relationship contracts. Synchronize at real audio segment boundaries; do not claim word timing. Half-duplex explicit turns prevent playback becoming a question. Scope changes invalidate stale work; expected validated navigation can preserve an active narration inside the same snapshot/analysis.

## Hardware and provider evaluation

Windows, Ryzen 5 5600H/12 logical CPUs, approximately 16 GB RAM, AMD integrated and RX 5500M graphics. CUDA is not available via nvidia-smi; no AMD inference acceleration is claimed. Evaluate CPU faster-whisper base.en int8 and Kokoro-82M ONNX with one English voice, retaining existing pinned Qwen 3.5 4B. No speech package was installed at baseline. Explicit turn boundaries avoid adding a VAD model until measurements justify one. Exact selected pins, model identities, hashes, licenses and observations are recorded below and in the evaluation/security reports. No automatic cloud fallback or runtime model download.

## Design/research before implementation

An original compact audio lens in the existing Copilot host: actual-audio-driven refractive 3D sphere, quiet graphite/teal surroundings, readable transcript, prominent start/finish/stop controls and citation timeline. Existing font/tokens remain; no marketing hero or decorative fake waveform. Expanded panel must leave source/architecture usable; mobile becomes a readable bounded sheet. Reduced motion and text-only/WebGL-unavailable alternatives are mandatory.

Reviewed 13 December 2026: Lusion storytelling hierarchy; Spline object/state interaction; CodeCharta real code-map focus; Linear AI contextual workflow; Awwwards interaction-design catalog; React Bits Orb's visual vocabulary (do not copy its decorative continuous animation); Aceternity/Magic UI component catalogs (no adoption); Motion accessibility; GSAP matchMedia lifecycle; Three AudioAnalyser; R3F on-demand rendering. Use existing Three.js and Web Audio, not additional render/animation libraries. Source URLs: https://lusion.co ; https://spline.design ; https://codecharta.com ; https://linear.app/ai ; https://www.awwwards.com ; https://reactbits.dev/backgrounds/orb ; https://ui.aceternity.com/components ; https://magicui.design/docs/components ; https://motion.dev/docs/react-accessibility ; https://gsap.com/docs/v3/GSAP/gsap.matchMedia()/ ; https://threejs.org/docs/ ; https://r3f.docs.pmnd.rs/advanced/scaling-performance . No proprietary asset or component copied.

## Capability ledger

Installed frontend-design instructions read/applied for composition, and playwright-cli read for native verification. Installed Next use-client guidance read before frontend changes. Relevant existing frontend/browser/accessibility/animation skills are available; only actual applied instructions will be counted. No dedicated speech, STT/TTS, VAD or Ollama skill is listed. Provider implementation uses authoritative upstream documentation and reviewed packages. Image generation is available but unnecessary for actual audio/source evidence. No unavailable skill is claimed. The [permanent frontend standard](../../FRONTEND_QUALITY_STANDARD.md) governs acceptance.

## Implemented provider and UI boundary

The optional speech adapter is `src/llm/speech.py`; `requirements-speech.txt` pins the selected optional packages. The core installation does not require speech packages or model weights. STT is faster-whisper **1.2.1**, base.en/int8 CPU with CTranslate2 **4.9.3**. TTS is kokoro-onnx **0.6.1**, Kokoro-82M v1.0 int8, ONNX Runtime **1.32.0**, `af_heart`, `en-us`, mono 24 kHz. Qwen remains `qwen3.5:4b`, digest `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04`. No second LLM or cloud speech service is introduced. Explicit bounded turns avoid another VAD model/dependency. Python, ONNX, CTranslate2, AudioWorklet and actual browser playback were exercised on Windows; CUDA/AMD inference acceleration is not claimed.

STT assets are from `Systran/faster-whisper-base.en` revision `3d3d5dee26484f91867d81cb899cfcf72b96be6c`. Kokoro assets are from the wrapper's `model-files-v1.0` release; upstream model revision `f3ff3571791e39611d31c381e3a41a3af07b4987` is recorded separately from converted-file identity. Exact expected file sizes/SHA-256 hashes are the `MODEL_FILES` contract in [speech.py](../../../../src/llm/speech.py). The six selected files total about 256 MiB. No floating-point duplicate model was downloaded. Hash pinning is not an upstream signature claim. See [security and licenses](SECURITY_AND_PRIVACY.md), especially GPL native dependencies.

`/v1/projects/{project}/copilot/guide` adds context, transcription, turn submission, validated segment plans, speech and navigation endpoints. Turns call the existing source-explanation submission/worker/cache path. History and an explicitly selected previous explanation are revalidated by owner, organization, project, snapshot, analysis and current source policy. There is no new conversation database or second assistant engine. Incoming dependency/communication questions use bounded batched graph exploration and a static neighborhood restricted to actual supplied source proofs. It is an excerpt, not a runtime trace or exhaustive feature proof.

The persistent microphone entry opens the existing Copilot host without starting recording. The selected-source entry reuses Phase 8 `CodeNavigationContext`, including current explanation, file/symbol/range and learning step. The same host survives authorized narration navigation inside an immutable version, while manual context changes, identity changes, backgrounding and closure discard stale activity. Product, Journey and Architecture remain the only X-Ray modes. Server-derived source, relationship, topic and step cues execute on actual segment playback; X-Ray focus waits for an actual entity layout and reports camera settlement. Motion can be disabled and reduced-motion preferences override animation. The real signal-driven Three lens renders on demand, caps DPR and suspends offscreen drawing. No new graphics package is installed.

## Local operator setup

Keep the existing local identity/OIDC isolation and server-only proxy credentials. In the existing Python environment:

```powershell
python -m pip install -r requirements-speech.txt
python -m scripts.setup_local_speech --directory outputs/local-speech --download
```

Set `BUILDSPHERE_SPEECH_ENABLED=true` and `BUILDSPHERE_SPEECH_MODEL_DIR` to that resolved directory for the API process, then restart the existing API/web/worker runtime. Setup is an explicit download/verification command, never an HTTP request side effect. Without optional packages/assets, capabilities report speech unavailable and the same source intelligence remains usable through typed questions and deterministic reading. Use HTTPS or a browser-trusted localhost origin for capture. No Auth0 configuration is required for the explicitly enabled isolated development identity; production authentication requirements remain unchanged.

## Skills and research ledger

Available and applied: installed `frontend-design` (composition/design plan), `frontend-ui-engineering` (native controls, responsive layout, tokens and states), `accessibility-engineering` (keyboard, reduced motion and browser/axe review), `security-and-hardening` (input/LLM boundaries, owned source/audio, retention and supply-chain review), `performance-optimization` (measured cancellation and latency; rejected grammar experiment retained in the evaluation ledger), `playwright-cli` (actual Edge verification). Installed Next use-client guidance was read before frontend work. The computer-use instructions/API were inspected for loopback availability; the shipped walkthrough instead captures the real browser playback graph and timestamped frames. The 21st read-only UI checker reviewed full view/style/orb files; applicable token/layout suggestions were addressed. No 21st component was copied.

Available but not used: image generation (real source/audio visualization required no generated asset), Figma animation/shader/design tools (no Figma deliverable), React Three Fiber design references (R3F is not installed), additional overlapping animation/component libraries. No dedicated installed STT, TTS, VAD or Ollama skill was available. No unavailable capability or human listening assessment is claimed.

Additional relevant authoritative research: [Ollama structured output guidance](https://docs.ollama.com/capabilities/structured-outputs), [llama.cpp grammar limits](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md). Schema constraints do not replace response validation. A dynamic text-pattern experiment was reverted after actual truncation/quality regressions; explicit identifier hints remain in the prompt. Numeric line assertions are still verified against actual cited spans and declaration text.
