# Phase 9 — acceptance record

14 December 2026. Phase 8 is accepted for development progression at `12335cee0230ecff866c854e144f7ab071896795`; see its [owner-decision record](../phase-08/DEVELOPMENT_ACCEPTANCE.md). No owner acceptance of Phase 9 is implied. **Phase 10 is not started.**

PASS below means the stated bounded engineering check passed, not unrestricted semantic, acoustic, accessibility or production certification. FAIL identifies an observed unresolved quality requirement. BLOCKED identifies verification needing unavailable physical/human access. The authoritative scope is roadmap Phase 9/master Part 6. Supporting details are in [evaluation](EVALUATION.md), [security](SECURITY_AND_PRIVACY.md) and the [evidence index](EVIDENCE.md).

| Requirement / brief sections | Engineering result | Evidence and practical boundary |
|---|---|---|
| Baseline, correct branch, permanent policies, no Phase 10 (§1,11) | PASS | Recorded accepted baseline, focused commits; final remote verification follows publication. No external auth/deployment/billing configured. |
| One shared contextual tutor (§2) | PASS | Existing Copilot host, source jobs/cache/worker, shared HTTP client and Phase 8 context; no second assistant store. |
| Hardware/provider/Windows evaluation and pinned provenance (§3) | PASS | CPU Whisper base.en/int8 and Kokoro-82M/int8; exact pins/hashes, optional install, no cloud fallback; GPL/native redistribution gates remain open. |
| Bounded coherent local audio → source → AI → validated speech (§3) | PASS | Real injected browser audio, actual Whisper/Qwen/Kokoro, bounded explicit turns; no raw-audio retention by default. |
| Physical microphone, human English listening/intelligibility (§3,10) | BLOCKED | No physical microphone or human listening evidence. Only English synthetic automation/configured en-us is verified; other languages not advertised as supported. |
| Explicit activation, listening/transcribing states, editable recognition (§4) | PASS | Zero automatic getUserMedia calls; one explicit call; actual track ended after Finish; recognized text requires submission. |
| Follow-up and Beginner/Developer/Advanced (§4,5) | PASS | Real model evaluation plus same-owner/version history enforcement. Failed grounded requests remain withheld. |
| Stop, cancellation distinction, pause/resume/replay/mute (§4) | PASS | Playback generation tokens and disposal, actual playback controls, separate backend acknowledgement; native speech preemption and acoustic barge-in are explicitly unavailable. |
| Permission/device/model/speech fallback (§4,9,10) | PASS | Native denied permission and text fallback; deterministic reading remains available; final failure/recovery ledger distinguishes deliberately injected outages. |
| Immutable file/symbol/range/explanation/topic/relationship context (§5) | PASS | Canonical server selection, actual discovered symbol, no invalid-scope fallback, history source revalidation. |
| Actual source/architecture/dependency/API/project questions (§5) | PASS | Bounded authorized search and static graph evidence; no invented target or execution claim. Coverage includes representative four repository snapshots and controlled relationships. |
| Reliable educational answers for the reviewed failure/regression set (§7) | PASS | Phase9.1 final12/12 repeated,9/9 broader and7/7 context completions. Historical rejections retained; literal citation checks still do not establish universal semantic correctness. |
| Real streaming, measured first token/audio and bounded retrieval/cache (§7) | PASS | Actual NDJSON provider stream and playback metrics; provisional claims are held until validation. No low-latency target is claimed passed. |
| Carried cancellation issue (§7) | PASS | 20,078 → 172 ms observed worker acknowledgements (n=1 each); stream closes, lease/fencing preserved; no native-kernel timing claim. |
| Validated code file/line/symbol and X-Ray camera/relationship cues (§6) | PASS | Same-version server-derived cues, actual playback boundaries, exact relationship highlight and camera-settled events; rejected earlier semantic clip excluded from acceptance. |
| Learning topic/step and evidence navigation (§6) | PASS | Trusted existing teaching contract and evidence-derived steps; source/topic scopes validated; educational order is not runtime order. |
| Exactly Product, Journey, Architecture; opt-out/reduced motion (§6) | PASS | Existing three modes retained; follow and motion controls, actual reduced-motion browser cases. |
| No source modification/commands/repository instruction authority (§6,9) | PASS | Navigation-only action surface, no arbitrary URL/TTS text, injection/source constraints and regression tests. |
| Premium audio-reactive accessible UI (§8) | PASS | Original Three lens driven by actual RMS/time, no idle continuous decorative render; existing tokens, readable citations, clear controls and persistent entry. Owner visual approval pending. |
| Desktop/tablet/mobile/keyboard/touch-size/text-only (§8,10) | PASS | Five widths, scoped axe, native controls, Escape focus return, light/forced colors, graphics loss/restoration. Real-device touch ergonomics still require owner review. |
| Human screen reader, native browser zoom, physical acoustics (§8,10) | BLOCKED | Headless zoom produced no zoom; no human screen-reader or physical speaker measurement. |
| Tenant ownership, sensitive/withheld source, mixed versions (§9) | PASS | Same-project peer isolation, current/post-TTS source checks, forged history/nav/TTS rejection; no general privacy/security guarantee. |
| Limits, concurrency, stale results, resource cleanup (§9) | PASS | Audio/JSON/history budgets, single speech slot, identity/context/visibility cancellation, URL/context/track cleanup and version checks. |
| Meaningful end-to-end evidence/performance/security/regression (§10) | PASS | Actual runtime screenshots and audible walkthroughs, test logs and bounded measurements. Reviewed Phase 9.1 source cases pass; physical/human criteria remain BLOCKED. |
| Documentation, focused commits, publication/exact seven-job CI (§11) | PASS only after final receipt | Five consolidated reports and safe curated artifacts; final chat receipt must establish exact remote SHA and seven successful conclusions. No earlier run substitutes. |

## Current Phase 9.1 acceptance snapshot

| Targeted requirement | Result | Evidence / limit |
|---|---|---|
| Correct rejected legitimate grounding without weakening guards | PASS | Final actual worker12/12 repeated; broader9/9 and context7/7; source bytes/cues verified; failed P19/P21 attempts retained. |
| Genuine safe source explanation under injection | PASS | Actual return-value explanation, no live/admin authority granted; not a counted refusal. Offline adversarial/path/ownership/mixed-source tests retained. |
| Warm cached-answer first audio below3s under documented condition | PASS | Four compatible audio-cache hits195–269ms; cold7.42s and first warm-model miss3.07s remain explicitly outside this passed condition. |
| Profile/optimize actual native, transfer, buffering and resource costs | PASS | Matched exact-text2/4-thread experiment, cold/warm browser samples, component/network data and scoped30-point resource observations. No universal target claim. |
| Stop/Pause/Resume/Replay/new-question reliability and cleanup | PASS | Reproduced and fixed quick-Replay contention; all five interruption and12 recovery checks passed; no stale old-run segments/navigation; native work can still finish afterStop. |
| Running-job acknowledgement below1s in representative measurements | PASS | Five running-job samples172–515ms; not native-kernel or acoustic preemption. |
| Preserve source, ownership, privacy and bounded retention | PASS | Scoped120s/16-entry/8MiB synthesized-audio cache; checks before/after hits; withheld cache and peer rejected; no raw microphone retention. |
| Physical microphone, human listening/acoustic/assistive review | BLOCKED | Product-owner checklist below; injected fixtures, machine axe and digital audio do not close it. |
| Bundled GPL/native/codec/voice redistribution clearance | BLOCKED | Exact installed versions/native hash/config recorded; source/build/notice and distribution review still required. No binaries/weights published. |
| Product-owner Phase9 visual/functional approval | BLOCKED | This is an engineering candidate for review, not owner acceptance. Phase10 remains unauthorized and not started. |

The current engineering readiness is **READY FOR PRODUCT-OWNER VISUAL AND FUNCTIONAL APPROVAL**, subject to the explicitly blocked human/release criteria. Final remote SHA and all seven hosted CI conclusions must be observed after the final publication commit; a baseline run is not substituted.

## Frontend quality acceptance checklist

### Product-owner manual verification for Phase 9.1

Open the running [local application](https://localhost:3455), select the explicitly enabled development identity and a reviewed project, and open its voice guide. The development banner remains intentional. Record the browser/device and each actual outcome below. These checks remain **BLOCKED pending the product owner's observations**; automated fixtures do not fill them in.

| Manual check | Steps | Status |
|---|---|---|
| Physical microphone | Choose Record question, grant permission, speak, then Finish; confirm the recording indicator stops. | BLOCKED |
| Ordinary English | Ask a natural project question; review and correct the transcript before submitting. | BLOCKED |
| Technical identifiers | Say a real file/function name such as `create_order`; inspect recognition of underscores and names. | BLOCKED |
| Speech intelligibility | Submit a source question and listen for understandable phrasing and pronunciation. | BLOCKED |
| Volume/playback quality | Check a comfortable existing system volume, mute/unmute the guide, and listen for clipping or dropouts. | BLOCKED |
| Follow-up conversation | Ask a related follow-up, switch explanation depth and verify it remains tied to the same source. | BLOCKED |
| Stop/new question | Stop during preparation and speech, then ask another question; confirm old speech/navigation never resumes. | BLOCKED |
| Pause/Resume/Replay | Pause active speech, resume it and replay the answer; verify audible behavior matches the controls. | BLOCKED |
| Source and X-Ray synchronization | Watch code highlights and the actual selected relationship/camera while listening; try Follow/motion opt-out. | BLOCKED |
| Native zoom/keyboard | Use browser zoom at 200%, Tab/Shift+Tab, Enter and Escape; check readable controls and focus return. Human screen-reader review also remains open. | BLOCKED |

These manual statuses do not replace the automated correction matrix and do not authorize Phase 10 or close licensing/authentication/release gates.

- [x] Applied the [permanent frontend quality standard](../../FRONTEND_QUALITY_STANDARD.md); researched relevant required references and recorded actual skills/libraries in [implementation](IMPLEMENTATION.md).
- [x] Reused approved existing design direction and renderer; actual source/audio data drives functionality; no fake microphone, waveform, AI output or architecture.
- [x] Ran actual local production build and inspected actual browser screenshots at desktop, tablet and mobile widths; exercised controls, reduced motion, permission denial and graphics failure.
- [x] Measured real resource/latency/render observations and explicitly bounded sample sizes and claims; retained observed failures.
- [x] Source/version/tenant/auth boundaries retained; no overlapping graphics library or paid service added.
- [ ] Physical microphone, human listening, accent and acoustic synchronization review.
- [ ] Human screen-reader/native-zoom and real-device touch review.
- [ ] Product-owner final visual and functional approval.

**Readiness: READY FOR PRODUCT-OWNER VISUAL AND FUNCTIONAL APPROVAL.** Phase9.1 engineering corrections and local verification are complete for review. Physical/human verification and owner acceptance remain blocked; native redistribution and all deferred external authentication, private authorization, erasure and deployment/release gates remain mandatory and outstanding. Green CI does not waive them. Phase10 is not begun.
