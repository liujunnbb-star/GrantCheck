"""GrantCheck | static structure, budget, effort, and milestone auditor for grant proposals.

Offline, Python 3.9+ standard library only. Audits Markdown/text proposals with an
optional JSON specification for missing required sections, budget arithmetic and
category caps, prose-vs-table budget drift, person-month caps, objective-to-milestone
coverage, word limits, and draft placeholders. Writes budget_summary.csv,
trace_matrix.md, report.json, and report.html.
"""
import argparse
import csv
import io
import json
import re
import sys
from html import escape
from pathlib import Path

SEV_ORDER = {"ERROR": 0, "WARN": 1, "INFO": 2}
HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
PLACEHOLDER_RE = re.compile(
    r"(?i)(?:\b(?:" + "TO" + "DO|" + "TB" + r"D|TBC|XXX)\b|\[\s*(?:" + "TO" + "DO|" + "TB" + r"D|INSERT|FILL)\b|"
    + "待" + "补充|待完善|待定|此处填写|略去)"
)
BUDGET_MENTION_RE = re.compile(
    r"(?i)(?:(?:申请|总|合计|拟申请)?(?:经费|预算)(?:总额|合计)?\s*(?:为|共|共计|约|:|：)?\s*([0-9]+(?:\.[0-9]+)?)"
    r"|\btotal\s+(?:requested\s+)?budget\s*(?:is|of|:)?\s*\$?([0-9]+(?:\.[0-9]+)?))"
)


def issue(severity, code, location=None, message="", hint=""):
    return {
        "severity": severity,
        "code": code,
        "location": location,
        "message": message,
        "hint": hint,
    }


def count_units(text):
    """Count CJK characters plus non-CJK word tokens."""
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    non_cjk = len(re.findall(r"[A-Za-z0-9_]+", text))
    return cjk + non_cjk


def parse_sections(text):
    """Split Markdown text into ordered sections with heading, line number, and body."""
    sections = []
    current = {"heading": "__preamble__", "line": 1, "level": 0, "body_lines": []}
    for lineno, line in enumerate(text.splitlines(), start=1):
        match = HEADING_RE.match(line)
        if match:
            sections.append({
                "heading": current["heading"],
                "line": current["line"],
                "level": current["level"],
                "body": "\n".join(current["body_lines"]).strip(),
            })
            current = {
                "heading": match.group(2).strip(),
                "line": lineno,
                "level": len(match.group(1)),
                "body_lines": [],
            }
        else:
            current["body_lines"].append(line)
    sections.append({
        "heading": current["heading"],
        "line": current["line"],
        "level": current["level"],
        "body": "\n".join(current["body_lines"]).strip(),
    })
    return [s for s in sections if s["heading"] != "__preamble__" or s["body"]]


def load_spec(path):
    if path is None:
        return {}
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise ValueError(f"spec file not found: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON spec {p}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("spec JSON must be an object")
    return data


def _num(val, label):
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{label} must be a number")
    return float(val)


def match_section(sections, spec_entry):
    aliases = spec_entry if isinstance(spec_entry, list) else [str(spec_entry)]
    norm_aliases = [a.strip().lower() for a in aliases if str(a).strip()]
    for sec in sections:
        if sec["heading"] == "__preamble__":
            continue
        h = sec["heading"].lower()
        if any(alias in h for alias in norm_aliases):
            return sec
    return None


def audit_proposal(doc_path, spec=None):
    p = Path(doc_path)
    if not p.exists() or not p.is_file():
        raise ValueError(f"proposal file not found: {p}")
    text = p.read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ValueError(f"proposal file is empty: {p}")
    spec = spec or {}
    sections = parse_sections(text)
    total_words = count_units(text)
    issues = []

    # 1. Required sections and short section check
    min_sec_words = int(spec.get("min_section_words", 15))
    required_sections = spec.get("required_sections", [])
    if not isinstance(required_sections, list):
        raise ValueError("required_sections must be a list")
    matched_sections = 0
    for req in required_sections:
        label = req[0] if isinstance(req, list) and req else str(req)
        found = match_section(sections, req)
        if found is None:
            issues.append(issue(
                "ERROR", "MISSING_SECTION", p.name,
                f"required section missing: {label}",
                "Add the required section heading matching the call/template.",
            ))
        else:
            matched_sections += 1
            sec_words = count_units(found["body"])
            if sec_words < min_sec_words:
                issues.append(issue(
                    "WARN", "SECTION_TOO_SHORT", f"{p.name}:{found['line']}",
                    f"section '{found['heading']}' has only {sec_words} units (min {min_sec_words})",
                    "Expand this section with concrete methodology, data, or justification.",
                ))

    # 2. Word limit check
    if "max_words" in spec and spec["max_words"] is not None:
        max_words = _num(spec["max_words"], "max_words")
        if total_words > max_words:
            issues.append(issue(
                "WARN", "WORD_LIMIT_EXCEEDED", p.name,
                f"proposal has {total_words} word/character units, exceeding max_words={int(max_words)}",
                "Tighten wording to fit the funder's length limit.",
            ))

    # 3. Placeholder detection
    for lineno, line in enumerate(text.splitlines(), start=1):
        match = PLACEHOLDER_RE.search(line)
        if match:
            issues.append(issue(
                "WARN", "PLACEHOLDER_TEXT", f"{p.name}:{lineno}",
                f"draft placeholder marker found: '{match.group(0)}'",
                "Replace unfinished placeholders before submission.",
            ))

    # 4. Budget arithmetic, category caps, and prose consistency
    budget_items = spec.get("budget_items", [])
    if not isinstance(budget_items, list):
        raise ValueError("budget_items must be a list")
    budget_rows = []
    category_totals = {}
    computed_total = 0.0
    for idx, item in enumerate(budget_items):
        if not isinstance(item, dict):
            raise ValueError(f"budget_items[{idx}] must be an object")
        name = str(item.get("name", f"item_{idx+1}")).strip()
        cat = str(item.get("category", "other")).strip().lower()
        amt = _num(item.get("amount"), f"budget_items[{idx}].amount")
        if amt < 0:
            issues.append(issue(
                "ERROR", "NEGATIVE_BUDGET_ITEM", f"budget:{name}",
                f"budget item '{name}' has negative amount {amt}",
                "Use non-negative budget values.",
            ))
        computed_total += amt
        category_totals[cat] = category_totals.get(cat, 0.0) + amt
        budget_rows.append({"name": name, "category": cat, "amount": round(amt, 4)})

    declared_total = None
    if "total_budget" in spec and spec["total_budget"] is not None:
        declared_total = _num(spec["total_budget"], "total_budget")
        if budget_items and abs(computed_total - declared_total) > 0.01:
            issues.append(issue(
                "ERROR", "BUDGET_SUM_MISMATCH", "budget",
                f"budget items sum to {computed_total:.2f}, but declared total_budget is {declared_total:.2f}",
                "Reconcile individual line items with the declared total.",
            ))

    base_total = declared_total if (declared_total and declared_total > 0) else computed_total
    category_caps = spec.get("category_caps", {})
    if not isinstance(category_caps, dict):
        raise ValueError("category_caps must be an object")
    if base_total > 0:
        for cat, cap in category_caps.items():
            cap_ratio = _num(cap, f"category_caps.{cat}")
            actual = category_totals.get(cat.lower(), 0.0)
            ratio = actual / base_total
            if ratio > cap_ratio + 1e-9:
                issues.append(issue(
                    "ERROR", "BUDGET_CAP_EXCEEDED", f"budget:{cat}",
                    f"category '{cat}' is {ratio*100:.1f}% ({actual:.2f}/{base_total:.2f}), exceeding cap {cap_ratio*100:.1f}%",
                    "Reduce spending in this category or verify funding agency cap rules.",
                ))

    target_budget = declared_total if declared_total is not None else (computed_total if budget_items else None)
    if target_budget is not None:
        for lineno, line in enumerate(text.splitlines(), start=1):
            for bm in BUDGET_MENTION_RE.finditer(line):
                raw_num = bm.group(1) or bm.group(2)
                if raw_num is None:
                    continue
                val = float(raw_num)
                if abs(val - target_budget) > 0.01:
                    issues.append(issue(
                        "WARN", "BUDGET_TEXT_MISMATCH", f"{p.name}:{lineno}",
                        f"prose states budget {val:.2f}, but budget table total is {target_budget:.2f}",
                        "Sync the budget number in prose with the final budget table.",
                    ))

    # 5. Team person-months check
    max_months = _num(spec.get("max_months_per_year", 12), "max_months_per_year")
    team = spec.get("team", [])
    if not isinstance(team, list):
        raise ValueError("team must be a list")
    for idx, member in enumerate(team):
        if not isinstance(member, dict):
            raise ValueError(f"team[{idx}] must be an object")
        mname = str(member.get("name", f"member_{idx+1}")).strip()
        mpy = _num(member.get("months_per_year", 0), f"team[{idx}].months_per_year")
        if mpy < 0 or mpy > max_months:
            issues.append(issue(
                "ERROR", "PERSON_MONTHS_EXCEEDED", f"team:{mname}",
                f"member '{mname}' has {mpy:g} months/year (allowed 0..{max_months:g})",
                "Keep annual person-months within the agency cap (typically <= 12).",
            ))

    # 6. Objectives <-> Milestones / Deliverables traceability
    objectives = spec.get("objectives", [])
    milestones = spec.get("milestones", [])
    deliverables = spec.get("deliverables", [])
    duration_months = spec.get("duration_months")
    if duration_months is not None:
        duration_months = _num(duration_months, "duration_months")

    obj_map = {}
    for idx, obj in enumerate(objectives):
        if isinstance(obj, str):
            oid, title = obj.strip(), obj.strip()
        elif isinstance(obj, dict):
            oid = str(obj.get("id", f"O{idx+1}")).strip()
            title = str(obj.get("title", oid)).strip()
        else:
            raise ValueError(f"objectives[{idx}] must be string or object")
        obj_map[oid] = {"id": oid, "title": title, "milestones": [], "deliverables": []}

    for idx, ms in enumerate(milestones):
        if not isinstance(ms, dict):
            raise ValueError(f"milestones[{idx}] must be an object")
        mid = str(ms.get("id", f"M{idx+1}")).strip()
        start_m = ms.get("start_month")
        end_m = ms.get("end_month")
        if start_m is not None and end_m is not None:
            sm = _num(start_m, f"milestones[{idx}].start_month")
            em = _num(end_m, f"milestones[{idx}].end_month")
            if sm <= 0 or em < sm or (duration_months is not None and em > duration_months):
                issues.append(issue(
                    "WARN", "MILESTONE_RANGE_INVALID", f"milestone:{mid}",
                    f"milestone '{mid}' spans M{sm:g}..M{em:g} outside valid duration 1..{duration_months or 'N/A'}",
                    "Adjust milestone months so start <= end within project duration.",
                ))
        for oid in ms.get("objectives", []):
            oid_s = str(oid).strip()
            if oid_s not in obj_map:
                issues.append(issue(
                    "ERROR", "UNKNOWN_OBJECTIVE_REF", f"milestone:{mid}",
                    f"milestone '{mid}' references unknown objective '{oid_s}'",
                    "Align milestone objective IDs with the objectives list.",
                ))
            else:
                obj_map[oid_s]["milestones"].append(mid)

    for idx, dlv in enumerate(deliverables):
        if not isinstance(dlv, dict):
            raise ValueError(f"deliverables[{idx}] must be an object")
        did = str(dlv.get("id", f"D{idx+1}")).strip()
        for oid in dlv.get("objectives", []):
            oid_s = str(oid).strip()
            if oid_s not in obj_map:
                issues.append(issue(
                    "ERROR", "UNKNOWN_OBJECTIVE_REF", f"deliverable:{did}",
                    f"deliverable '{did}' references unknown objective '{oid_s}'",
                    "Align deliverable objective IDs with the objectives list.",
                ))
            else:
                obj_map[oid_s]["deliverables"].append(did)

    for oid, info in obj_map.items():
        if not info["milestones"] and not info["deliverables"]:
            issues.append(issue(
                "ERROR", "UNCOVERED_OBJECTIVE", f"objective:{oid}",
                f"objective '{oid}' ({info['title']}) has no linked milestone or deliverable",
                "Link at least one milestone or concrete deliverable to every objective.",
            ))

    issues.sort(key=lambda item: (SEV_ORDER[item["severity"]], item.get("location") or "", item["code"]))
    counts = {sev: sum(1 for item in issues if item["severity"] == sev) for sev in SEV_ORDER}
    currency = str(spec.get("currency", "10k CNY")).strip()
    return {
        "summary": {
            "proposal": p.name,
            "sections_found": len([s for s in sections if s["heading"] != "__preamble__"]),
            "required_sections_matched": matched_sections,
            "required_sections_total": len(required_sections),
            "word_units": total_words,
            "currency": currency,
            "declared_budget": declared_total,
            "computed_budget": round(computed_total, 4),
            "objectives": len(obj_map),
            "errors": counts["ERROR"],
            "warnings": counts["WARN"],
            "infos": counts["INFO"],
        },
        "budget": budget_rows,
        "category_totals": {k: round(v, 4) for k, v in sorted(category_totals.items())},
        "trace": list(obj_map.values()),
        "issues": issues,
    }


def render_budget_csv(report):
    buf = io.StringIO()
    writer = csv.writer(buf)
    total = report["summary"]["declared_budget"] or report["summary"]["computed_budget"] or 0.0
    writer.writerow(["name", "category", "amount", "share_pct"])
    for row in report["budget"]:
        share = f"{(row['amount'] / total * 100):.2f}%" if total > 0 else "0.00%"
        writer.writerow([row["name"], row["category"], f"{row['amount']:.2f}", share])
    writer.writerow(["COMPUTED_TOTAL", "", f"{report['summary']['computed_budget']:.2f}", ""])
    if report["summary"]["declared_budget"] is not None:
        writer.writerow(["DECLARED_TOTAL", "", f"{report['summary']['declared_budget']:.2f}", ""])
    return buf.getvalue()


def render_trace_md(report):
    lines = ["# Objective Traceability Matrix", ""]
    if not report["trace"]:
        lines.append("No objectives specified in spec.")
        return "\n".join(lines) + "\n"
    lines.append("| Objective | Title | Milestones | Deliverables | Status |")
    lines.append("|---|---|---|---|---|")
    for row in report["trace"]:
        ms = ", ".join(row["milestones"]) or "—"
        dlv = ", ".join(row["deliverables"]) or "—"
        status = "COVERED" if (row["milestones"] or row["deliverables"]) else "UNCOVERED"
        lines.append(f"| {row['id']} | {row['title']} | {ms} | {dlv} | {status} |")
    return "\n".join(lines) + "\n"


def render_html(report):
    def h(val):
        return escape(str(val), quote=True)

    s = report["summary"]
    budget_disp = f"{s['computed_budget']:.2f}" if s["declared_budget"] is None else f"{s['computed_budget']:.2f} / {s['declared_budget']:.2f}"
    head = (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>GrantCheck · Proposal Audit</title><style>"
        "*{box-sizing:border-box}body{margin:0 auto;padding:5vw 4vw;max-width:1040px;"
        "font:15px/1.55 system-ui,sans-serif;color:#1e2a2d;background:#faf8f2}"
        "header{font:bold 13px/1.2 ui-monospace,Consolas,monospace;letter-spacing:2.4px;color:#0b6158}"
        "h1{font:normal clamp(28px,5vw,44px) Georgia,serif;margin:18px 0 6px}p{color:#58686b}"
        ".cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:22px 0}"
        ".card{background:#fff;border:1px solid #e2ded2;border-radius:10px;padding:14px 16px}"
        ".card b{display:block;font:700 26px/1.1 Georgia,serif;margin-bottom:4px}"
        ".card span{font:600 11px ui-monospace,Consolas,monospace;color:#6a787a}"
        ".card.ERROR b{color:#b23a2a}.card.WARN b{color:#9a6a00}section{margin:30px 0}"
        "h2{font:normal 24px Georgia,serif}"
        "table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e2ded2;font-size:14px}"
        "th,td{padding:9px;border-bottom:1px solid #ece8dc;text-align:left;vertical-align:top}"
        "th{background:#f1eee4;font:600 11px ui-monospace,Consolas,monospace;text-transform:uppercase;color:#526265}"
        ".badge{display:inline-block;padding:2px 7px;border-radius:999px;font:700 11px ui-monospace,Consolas,monospace}"
        ".badge.ERROR{background:#f7dfd9;color:#9c2f20}.badge.WARN{background:#f6ecd0;color:#7c5600}"
        ".badge.INFO{background:#e1ebf5;color:#275278}"
        "code{font-family:ui-monospace,Consolas,monospace}"
        ".note{background:#fff;border-left:3px solid #0b6158;padding:12px 16px;margin:18px 0;color:#4c5c5f}"
        ".table-wrap{overflow-x:auto}@media(max-width:760px){th,td{padding:7px;font-size:12px}}</style>"
        "<header>◩ &nbsp; GRANT CHECK &nbsp; / &nbsp; PROPOSAL AUDIT</header>"
        "<h1>Do proposal structure, budget, and milestones align?</h1>"
        f"<p>Document <b>{h(s['proposal'])}</b> · sections <b>{s['required_sections_matched']}/{s['required_sections_total']}</b> · "
        f"units <b>{s['word_units']}</b> · budget ({h(s['currency'])}) <b>{h(budget_disp)}</b></p>"
    )
    cards = (
        '<div class="cards">'
        f'<div class="card ERROR"><b>{s["errors"]}</b><span>ERROR</span></div>'
        f'<div class="card WARN"><b>{s["warnings"]}</b><span>WARN</span></div>'
        f'<div class="card"><b>{s["word_units"]}</b><span>WORD UNITS</span></div>'
        f'<div class="card"><b>{s["objectives"]}</b><span>OBJECTIVES</span></div>'
        "</div>"
    )
    rows = "".join(
        f'<tr><td><span class="badge {h(i["severity"])}">{h(i["severity"])}</span></td>'
        f'<td><code>{h(i["code"])}</code></td>'
        f'<td><code>{h(i.get("location") or "—")}</code></td>'
        f'<td>{h(i["message"])}</td><td>{h(i["hint"])}</td></tr>'
        for i in report["issues"]
    )
    table = (
        '<section><h2>Findings</h2><div class="table-wrap"><table><thead><tr>'
        "<th>Severity</th><th>Code</th><th>Location</th><th>Finding</th><th>Fix Hint</th>"
        "</tr></thead><tbody>"
        + (rows or '<tr><td colspan="5">No structural, budget, or traceability issues found.</td></tr>')
        + "</tbody></table></div></section>"
    )
    tail = (
        '<div class="note">Deterministic formal check only. It does not judge scientific novelty, '
        "funding competitiveness, or agency-specific legal rules; verify against the latest call guidelines. "
        "Keep unpublished proposals and budgets local."
        "<br><br>仅做确定性结构、预算与一致性核对；不评估科学创新性或替代最新指南条文。"
        "未公开申请书与预算表请留在本地。</div></html>"
    )
    return head + cards + table + tail


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    audit_p = sub.add_parser("audit", help="audit a grant/thesis proposal and optional JSON spec")
    audit_p.add_argument("proposal", type=Path, help="Markdown or plain-text proposal")
    audit_p.add_argument("--spec", type=Path, default=None, help="JSON specification for sections, budget, team, and milestones")
    audit_p.add_argument("--out", type=Path, default=Path("out"), help="output report directory")
    args = parser.parse_args(argv)
    try:
        spec = load_spec(args.spec)
        report = audit_proposal(args.proposal, spec=spec)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "budget_summary.csv").write_text(render_budget_csv(report), encoding="utf-8")
        (args.out / "trace_matrix.md").write_text(render_trace_md(report), encoding="utf-8")
        (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        (args.out / "report.html").write_text(render_html(report), encoding="utf-8")
        s = report["summary"]
        print(
            f"PROPOSAL {s['proposal']}  UNITS {s['word_units']}  BUDGET {s['computed_budget']:.2f} "
            f"ERROR {s['errors']}  WARN {s['warnings']}  INFO {s['infos']}"
        )
        for item in report["issues"]:
            print(f"  {item['severity']:<5} {item['code']} {item.get('location') or '-'} — {item['message']}")
        if s["errors"]:
            return 2
        if s["warnings"]:
            return 1
        return 0
    except (OSError, ValueError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
