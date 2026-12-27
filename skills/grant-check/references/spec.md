# GrantCheck Specification & Rules

## Spec JSON Schema (`proposal.json`)

```json
{
  "currency": "10k CNY",
  "max_words": 5000,
  "min_section_words": 20,
  "duration_months": 36,
  "max_months_per_year": 12,
  "required_sections": [
    ["立项依据", "Background"],
    ["研究内容", "Research Plan"],
    ["可行性分析", "Feasibility"],
    ["经费预算", "Budget"]
  ],
  "total_budget": 30.0,
  "category_caps": {
    "equipment": 0.30,
    "labor": 0.35
  },
  "budget_items": [
    {"name": "Edge testbed", "category": "equipment", "amount": 8.0},
    {"name": "Graduate stipends", "category": "labor", "amount": 10.0}
  ],
  "team": [
    {"name": "PI", "months_per_year": 8}
  ],
  "objectives": [
    {"id": "O1", "title": "Low-overhead routing"}
  ],
  "milestones": [
    {"id": "M1", "start_month": 1, "end_month": 12, "objectives": ["O1"]}
  ],
  "deliverables": [
    {"id": "D1", "objectives": ["O1"]}
  ]
}
```

## Check Codes

- **ERROR**: `MISSING_SECTION`, `NEGATIVE_BUDGET_ITEM`, `BUDGET_SUM_MISMATCH`, `BUDGET_CAP_EXCEEDED`, `PERSON_MONTHS_EXCEEDED`, `UNCOVERED_OBJECTIVE`, `UNKNOWN_OBJECTIVE_REF`
- **WARN**: `SECTION_TOO_SHORT`, `WORD_LIMIT_EXCEEDED`, `PLACEHOLDER_TEXT`, `BUDGET_TEXT_MISMATCH`, `MILESTONE_RANGE_INVALID`

## Exit Codes

- `0`: clean (no ERROR or WARN)
- `1`: WARN only
- `2`: ERROR or invalid input

## Scope Limits

- Formal consistency check only; does not evaluate scientific merit or replace official funding call guidelines.
- Keep private drafts and financial sheets local.
