# Benchmark traceability investigation

The existing core 1.0.0 SRS failures were reproduced directly through the deterministic evaluator in scripted mode.

| Task | Section coverage | Requirement traceability | Score | Outcome |
| --- | --- | --- | --- | --- |
| brief-srs-fitslot | 1.0 | 0.4286 | 0.7143 | Below the 0.75 threshold |
| srs-completeness-fitslot | 1.0 | 0.4286 | 0.7143 | Below the 0.75 threshold |

Both tasks reuse a narrative that references three of seven requirements. Missing references are CON-001, FR-003, NFR-001 and NFR-002. The negative control still passes by detecting an intentionally incomplete narrative.

The application assembles canonical requirement sections through `src/intelligence/srs.py`. The benchmark tasks evaluate the authored narrative itself. Adding canonical requirements to that scored text would change what the traceability rubric measures. The current failures accurately describe the supplied narrative under the existing rubric.

The dataset, evaluator and threshold remain intact. A corrected reference narrative should be introduced through an explicitly versioned dataset with its reference content reviewed for actual requirement coverage. These scripted results establish scoring behavior. They do not measure a live model.
