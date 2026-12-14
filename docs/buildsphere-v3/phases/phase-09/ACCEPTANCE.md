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
| Reliable educational answer completeness and remaining Flask grounding (§7) | FAIL | Intermediate 8/9 completion; legitimate Flask/overview attempts withheld. Literal citation checks cannot establish all semantic claims. See retained final evaluation rather than treating abstention as a correct completed answer. |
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
| Meaningful end-to-end evidence/performance/security/regression (§10) | PASS | Actual runtime screenshots and digital audible walkthroughs, test logs and bounded measurements. Physical criteria remain BLOCKED and AI quality FAIL above. |
| Documentation, focused commits, publication/exact seven-job CI (§11) | PASS only after final receipt | Five consolidated reports and safe curated artifacts; final chat receipt must establish exact remote SHA and seven successful conclusions. No earlier run substitutes. |

## Frontend quality acceptance checklist

- [x] Applied the [permanent frontend quality standard](../../FRONTEND_QUALITY_STANDARD.md); researched relevant required references and recorded actual skills/libraries in [implementation](IMPLEMENTATION.md).
- [x] Reused approved existing design direction and renderer; actual source/audio data drives functionality; no fake microphone, waveform, AI output or architecture.
- [x] Ran actual local production build and inspected actual browser screenshots at desktop, tablet and mobile widths; exercised controls, reduced motion, permission denial and graphics failure.
- [x] Measured real resource/latency/render observations and explicitly bounded sample sizes and claims; retained observed failures.
- [x] Source/version/tenant/auth boundaries retained; no overlapping graphics library or paid service added.
- [ ] Physical microphone, human listening, accent and acoustic synchronization review.
- [ ] Human screen-reader/native-zoom and real-device touch review.
- [ ] Product-owner final visual and functional approval.

**Readiness: REQUIRES ADDITIONAL PHASE 9 CORRECTIONS.** The interface and local pipeline are implemented, but failed legitimate educational/grounding attempts and the blocked human/physical criteria must not be called complete acceptance. The owner may review the working candidate; no Phase 10 authorization or production waiver follows from green CI. External authentication/OAuth/passwordless/recovery/abuse, private authorization, erasure, native-license redistribution and pre-production release checks remain mandatory and outstanding.
