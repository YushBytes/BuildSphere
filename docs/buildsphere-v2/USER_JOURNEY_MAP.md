# User journeys

| Objective | Route sequence and evidence | Decision point |
| --- | --- | --- |
| Build an idea | Home → project → Intelligence idea revision → brief → planning run → quality → delivery review | Review the exact specification snapshot before planning. |
| Understand a repository | Project → repository import → completed analysis → X-Ray → node evidence → source | Show import failure or incomplete analysis before suggesting exploration. |
| Learn a project | Analysis → component explanation → source reference → practice question → saved progress | Associate learning progress with the analysis version. |
| Improve quality | Quality run → finding → recovery case → proposed diff → independent verification | Require explicit approval of the exact proposal. |
| Monitor agents | Workflow run → ordered events → execution → action and results | Surface any pending decision with the operation digest. |
| Compare versions | Choose two completed analyses → compare paths and relationships → inspect evidence | Explain whether a change reflects code, parser coverage or missing evidence. |

These routes are implemented at the bounded scopes documented in USER_GUIDE.md. TEST_REPORT.md distinguishes browser contract checks, actual repository/provider checks and outstanding full-journey verification.
