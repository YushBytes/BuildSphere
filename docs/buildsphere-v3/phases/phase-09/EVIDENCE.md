# Phase 9 — runtime evidence and review

Review date: 14 December 2026. Read the [acceptance matrix](ACCEPTANCE.md) before treating this candidate as approved. The five consolidated reports are [implementation](IMPLEMENTATION.md), [evaluation/performance](EVALUATION.md), [security/privacy](SECURITY_AND_PRIVACY.md), [acceptance](ACCEPTANCE.md) and this index. Phase 10 has not begun.

## Current Phase 9.1 correction evidence

Review the corrected [audible source walkthrough](evidence/corrections/voice-guide-corrected.mp4), [desktop](evidence/corrections/guide-answer-desktop.png), [mobile](evidence/corrections/guide-answer-mobile.png) and [playback state](evidence/corrections/guide-playback-desktop.png). This is actual browser playback captured from the same audio graph as the timestamped frames, with real source highlights and the explicitly labeled validated reading action. H.264/AAC streams and an exported frame were inspected; mobile had no horizontal overflow. It is not human listening or physical-speaker evidence. [Events](evidence/corrections/walkthrough-events.json), [encoding](evidence/corrections/walkthrough-encoding.json).

- [Paired before/after diagnosis](evidence/corrections/paired-grounding.json), [final12 repeated worker requests](evidence/corrections/workflow-repeat.json), [final9 source requests](evidence/corrections/ai-evaluation.json) and [7 context/adversarial cases](evidence/corrections/context-evaluation.json). The adversarial case completed an actual safe return-value explanation. Intermediate [P21 failure](evidence/corrections/ai-evaluation-prompt21.json) and [direct diagnostic](evidence/corrections/regression-diagnostic.json) remain visible; they are not final quality passes.
- [Matched browser baseline](evidence/corrections/browser-latency-before.json), [corrected cold/cache-miss/cache-hit observations](evidence/corrections/browser-latency-after.json), [final network/buffering profile](evidence/corrections/browser-latency-after-network.json), [counterbalanced exact-text thread experiment](evidence/corrections/native-threads.json) and [exploratory native profile](evidence/corrections/speech-before.json). Do not conflate warm model, compatible audio cache and process-cold conditions.
- [Reproduced interruption failure](evidence/corrections/browser-interruption-before-recovery.json), [final five interruption checks](evidence/corrections/browser-interruption.json), [12 recovery/policy checks](evidence/corrections/browser-quality-gates.json), [five running-job cancellations](evidence/corrections/cancellation.json), [responsive/permission/graphics/keyboard checks](evidence/corrections/browser-accessibility.json) and [scoped resources](evidence/corrections/resource-observations.json).
- [54 backend source/voice/cache/provider tests](evidence/corrections/targeted-tests.log), [140 frontend tests](evidence/corrections/frontend-tests.log), [six dedicated bounded retry tests](evidence/corrections/retry-tests.log) (included in140, not additional distinct tests), [mypy210](evidence/corrections/mypy.log), [strict lint](evidence/corrections/strict-lint.log), [frontend lint](evidence/corrections/frontend-lint.log), [typecheck](evidence/corrections/typecheck.log), [production build](evidence/corrections/web-build.log) and [client bundle boundary scan](evidence/corrections/bundle-scan.log).
- [Actual native versions/license/build disposition](evidence/corrections/native-license.json), [compact metadata](evidence/corrections/summary.json), [SHA-256 artifact manifest](evidence/corrections/manifest.json). No native binary, weight, private review key/config or raw microphone recording is published. Text evidence uses canonical LF and incidental trailing log whitespace is normalized; hashes apply to published copies. Original raw logs remain in local verification outputs.

The five existing reports are updated rather than duplicated. The historical Phase9 screenshots/videos and rejected attempts below remain historical evidence. Product-owner [manual checks](ACCEPTANCE.md) and [distribution/release gates](SECURITY_AND_PRIVACY.md) remain open. Exact final GitHub publication and seven CI conclusions are reported after publication, without predicting the document commit's own SHA.

## Historical Phase 9 genuine audible walkthroughs

1. [Code Explorer source tutor](evidence/voice-guide-walkthrough.mp4): genuine validated prompt-19 Qwen answer, local Kokoro playback, actual Pause/Resume, transcript/citations and source cues for `create_order`, its source context and `persist_order`. [Playback and navigation ledger](evidence/walkthrough-events.json), [encoding verification](evidence/walkthrough-encoding.json).
2. [Project X-Ray relationship tutor](evidence/voice-guide-xray.mp4): genuine local narration of the actual direct `create_order → persist_order` relationship, exact edge highlight, actual camera settlement and Pause/Resume. Exactly Product, Journey and Architecture remain available. [Playback/camera ledger](evidence/xray-walkthrough-events.json), [encoding verification](evidence/xray-walkthrough-encoding.json).

Both MP4s combine timestamped **actual browser screencast frames with a digital tap of that same browser's playback graph after its mute control**. They do not overlay an independent TTS soundtrack. H.264 video and AAC 48 kHz audio streams were checked with ffprobe and exported frames were visually inspected. Digital capture establishes playback content and UI coordination, **not human listening quality, physical speaker output or acoustic stop/synchronization latency**. The earlier wrong-caller clip is excluded from accepted walkthroughs; its [rejected semantic-review ledger](evidence/xray-semantic-review-rejected.json) and [prompt-18 withheld attempt](evidence/xray-walkthrough-prompt18-withheld.json) preserve the failure history.

## Fifteen actual runtime screenshots

| State | Screenshot | Review purpose |
|---|---|---|
| Desktop ready | [Open](evidence/guide-ready-desktop.png) | Persistent entry, native controls, existing source host |
| Tablet ready | [Open](evidence/guide-ready-tablet.png) | 768 px layout |
| Mobile ready | [Open](evidence/guide-ready-mobile.png) | 390 px reduced-motion sheet; scroll for remaining controls |
| Light theme | [Open](evidence/guide-light-desktop.png) | Theme tokens and readable controls |
| Listening | [Open](evidence/guide-listening-fixture.png) | Explicit activation and real AudioWorklet input from labeled synthetic fixture |
| Transcript review | [Open](evidence/guide-transcript-review.png) | Actual Whisper result, editable before submission |
| Permission denial | [Open](evidence/guide-permission-denied.png) | Native denied permission and text fallback |
| Code playback | [Open](evidence/guide-playback-desktop.png) | Real local speech state and source |
| Paused | [Open](evidence/guide-paused-desktop.png) | Actual Pause/Resume controls |
| Cited answer | [Open](evidence/guide-answer-desktop.png) | AI interpretation, citations and reading action |
| X-Ray playback | [Open](evidence/guide-xray-playback.png) | Actual selected entity, relationship and reactive lens |
| X-Ray answer | [Open](evidence/guide-xray-answer.png) | Correct direct-pair narration and cited source |
| End-to-end voice | [Open](evidence/guide-voice-end-to-end.png) | Actual injected capture → Whisper → reviewed submission → Qwen → Kokoro playback |
| Learning advancement | [Open](evidence/guide-learning-step.png) | Narration advanced to a different existing evidence-backed step |
| Understand Source | [Open](evidence/guide-understand-source.png) | Existing source-inspector button opened the same canonical contextual guide |

## Machine-readable evidence

- [Final nine-request AI series](evidence/ai-evaluation.json), [seven contextual cases](evidence/context-evaluation.json), [compact summary](evidence/evaluation-summary.json). These include failures and exact prompt/model/source identities. Intermediate [prompt-17 AI](evidence/ai-evaluation-prompt17.json) and [context](evidence/context-evaluation-prompt17.json) records explain the correction; they are not final quality passes.
- [Actual responsive/permission/accessibility/graphics tests](evidence/browser-accessibility.json); injected synthetic audio is explicitly distinguished from a physical microphone. Headless zoom did not change viewport or DPR, so native zoom remains open.
- [Failure, recovery, version and concurrency checks](evidence/browser-quality-gates.json); deliberate TTS transport failure and the isolated model-outage harness are labeled. No failure fixture is represented as a real infrastructure incident.
- [Full injected-audio and learning journeys](evidence/browser-final-journeys.json), [Understand Source context entry](evidence/browser-understand.json). The first submits actual reviewed recognition without substituting a typed question; the learning journey observes a different validated step and actual focus event.
- [Browser visualization measurement](evidence/browser-performance.json), [independent actual inference overlap](evidence/concurrent-inference-window.json), [resource sample scope](evidence/resource-observations.json). Short samples and ten open/close cycles are not an hours-long stability guarantee.
- [Cancellation before polling](evidence/cancellation-before-polling.json), [final cancellation](evidence/cancellation.json), [native provider smoke](evidence/provider-smoke.json).
- [Final frontend 134-test suite](evidence/frontend-unit-serial.log), [preceding four timeouts](evidence/frontend-unit-final.log), [final 52-test source/voice/provider suite](evidence/voice-prompt19-regression.log), [29-test worker regression](evidence/worker-voice-regression.log), [8-test cue/discovery regression](evidence/voice-cue-regression.log), [Windows exact filesystem rerun](evidence/filesystem-regression.log), [209-file mypy](evidence/mypy-full.log), [strict lint](evidence/strict-lint.log), [format](evidence/format-check.log), [production build](evidence/web-build.log), [client bundle boundary scan](evidence/bundle-scan.log).
- [Optional speech dependency advisory audit](evidence/speech-dependency-audit.json), [audit summary](evidence/speech-dependency-audit.log). No known vulnerabilities in 30 resolved dependencies at review time; GPL/native/voice redistribution remains a separate mandatory release review.
- [SHA-256 artifact manifest](evidence/manifest.json). Text evidence is published with canonical LF newlines; hashes apply to these published copies. No service key, private review configuration, model weights, native binaries, virtual environment or raw microphone recording is included.

The [complete local backend invocation summary](evidence/backend-regression.log) records 1,221 passed, 28 skipped and three Windows filesystem failures; the curated exact rerun records two passes and one environment skip. Full frame sequences and verbose service logs are intentionally not duplicated into the repository. Hosted CI must run the complete PostgreSQL and SQLite suites against the final published commit.

## Local review and publication

The review app uses HTTPS localhost port **3455**, the existing explicitly enabled isolated development identity and disposable review data. The unverified-authentication banner is intentional. Persistent microphone opens the shared guide; **Record question** alone activates capture. Ask a source-backed question, review recognized text, select depth, Pause/Resume/Stop/Replay, and disable Follow source cues or animation to inspect opt-out behavior. X-Ray retains its three primary modes. External Auth0 configuration remains deferred.

Physical microphone, human intelligibility/accent/screen-reader/native-zoom and product-owner visual/functional approval remain unverified. The final delivery receipt supplies the actual remote SHA and all seven observed hosted CI conclusions after publication; baseline checks or a pending run never count as final CI. No new commit is created merely to predict or embed its own SHA.
