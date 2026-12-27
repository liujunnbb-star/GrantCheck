# GrantCheck

**Before submitting a grant application or thesis proposal, catch budget math errors, category cap overruns, prose-vs-table budget drift, and uncovered objectives offline.**

GrantCheck is an agent skill and offline Python auditor that inspects Markdown/plain-text proposals alongside an optional JSON specification for required sections, word limits, draft placeholders, budget arithmetic, category caps, annual person-month limits, and objective-to-milestone traceability.

## Try it locally

```sh
python skills/grant-check/scripts/grant_check.py audit demo/proposal.md \
  --spec demo/proposal.json --out demo/preview
```

The synthetic demo (`demo/proposal.md` + `demo/proposal.json`) deliberately includes a missing required section, a budget sum mismatch (`28.50` vs `30.00`), an equipment cap overrun (`38.3% > 30.0%`), an over-allocated team member (`14 months/year`), an uncovered objective (`O3`), an unknown objective reference (`O9`), an out-of-range milestone, prose-vs-table budget drift (`32.00` vs `30.00`), a short section, and a draft placeholder. It reports **6 ERROR, 4 WARN** and exits with code `2`. Outputs: `budget_summary.csv`, `trace_matrix.md`, `report.json`, `report.html`.

## Use with an agent

Copy `skills/grant-check` into `$CODEX_HOME/skills`, `~/.codex/skills`, or `.claude/skills`. Then:

> Use $grant-check to audit my proposal draft and budget JSON for missing sections, budget mismatches, category caps, effort caps, and uncovered objectives. Do not invent figures.

## Scope and limitations

- Offline, Python 3.9+ standard library only; works on Markdown/text + JSON spec.
- Checks formal structure, arithmetic, and traceability only; does not judge scientific novelty or replace agency call guidelines.
- Keep unpublished proposals and budgets local.

## License

MIT. The demo proposal and budget are synthetic.
