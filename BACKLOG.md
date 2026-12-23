# v0.2 — Platform Foundation

Run both test suites before merging. Changes should be reviewable independently.

| Order | Work | Acceptance check |
| --- | --- | --- |
| 0 | Local reference store (implemented) | Retry, conflict, rollback and restart tests pass. |
| 1 | PostgreSQL schema and migrations | Empty installation upgrades. Run the same evidence tests on PostgreSQL. Record each collection separately, including A → B → A. |
| 2 | Authenticated import and read API | Retrying a collection is safe. Report invalid row numbers. Reject reads across installations. Return evidence IDs and timestamps. |
| 3 | Review identity matches | Two clubs both use ID 7. Keep them distinct. Confirm and undo a proposed association with history preserved. |
| 4 | Interview and review API | Preserve original answer and corrected proposal. A rejected or unknown answer leaves the gap open. The server supplies reviewer identity. |
| 5 | Connect the browser | Show source conflicts and pending decisions in everyday language. Reload after restart and verify the same evidence. Export only authorised records. |
| 6 | Repeatable deployment | One documented Compose startup on a clean rootless runtime. Verify persistence after restart and run tests in CI. |

## Demonstration gate

Import two fictional club inventories with overlapping IDs. A third source reports a repair. Ask who usually helps. Confirm one answer, reject another, restart and trace the confirmed answer back to the original words. No inferred support assignment or model credentials required.

## Following milestones

Add asset links, documentation inheritance and a dependency view. Test a replaceable interview model against the manual baseline. Expand to signed marketplace integrations and permission-filtered MCP after the evidence boundary is proven.
