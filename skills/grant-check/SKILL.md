---
name: grant-check
description: "Audit grant applications and thesis proposals for required sections, budget arithmetic, category caps, prose-vs-table budget consistency, annual person-month limits, objective-to-milestone coverage, word counts, and unfinished draft markers. Use for 基金本子体检、申请书检查、经费预算核对、开题报告检查、grant proposal audit, budget consistency, milestone traceability."
---

# GrantCheck

Verify that a grant application or thesis proposal is structurally complete and internally consistent before submission.

1. Collect the proposal text (Markdown or plain text) and an optional JSON spec describing required sections, word limit, budget line items, category caps, team person-months, objectives, and milestones.
2. Run the offline audit:

   ```sh
   python "<skill>/scripts/grant_check.py" audit proposal.md --spec proposal.json --out "<report-dir>"
   ```

   Outputs: `budget_summary.csv`, `trace_matrix.md`, `report.json`, `report.html`.
   Exit codes: `0` no ERROR/WARN, `1` WARN only, `2` ERROR found or invalid input.
3. Resolve ERROR findings first: `MISSING_SECTION`, `BUDGET_SUM_MISMATCH`, `BUDGET_CAP_EXCEEDED`, `PERSON_MONTHS_EXCEEDED`, `UNCOVERED_OBJECTIVE`, `UNKNOWN_OBJECTIVE_REF`.
4. Resolve WARN findings next: `BUDGET_TEXT_MISMATCH` (prose total vs budget table), `WORD_LIMIT_EXCEEDED`, `SECTION_TOO_SHORT`, `PLACEHOLDER_TEXT`, and `MILESTONE_RANGE_INVALID`.
5. Never invent budget figures, deliverables, or scientific claims; ask the author to confirm changes. Clearly note that this tool checks formal structure and arithmetic rather than scientific novelty or agency policy changes. Keep unpublished proposals local.

See [the specification guide](references/spec.md).
