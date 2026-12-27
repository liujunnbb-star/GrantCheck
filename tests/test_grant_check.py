"""Tests for the GrantCheck grant/proposal auditor."""
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "grant-check" / "scripts" / "grant_check.py"
spec = importlib.util.spec_from_file_location("grant_check", SCRIPT)
gc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gc)


def run(args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = gc.main(args)
    return code, out.getvalue(), err.getvalue()


def write(root, name, content):
    path = root / name
    path.write_text(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False), encoding="utf-8")
    return path


class GrantCheckTests(unittest.TestCase):
    def test_clean_proposal_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = write(root, "prop.md", (
                "# Proposal\n\n## Background\n" + ("word " * 25) +
                "\n\n## Budget\nTotal budget: 20.0 units covering compute and staff.\n" + ("detail " * 20)
            ))
            spec_p = write(root, "spec.json", {
                "max_words": 200,
                "min_section_words": 15,
                "duration_months": 24,
                "required_sections": [["Background"], ["Budget"]],
                "total_budget": 20.0,
                "category_caps": {"equipment": 0.5, "labor": 0.5},
                "budget_items": [
                    {"name": "Compute", "category": "equipment", "amount": 10.0},
                    {"name": "Stipend", "category": "labor", "amount": 10.0},
                ],
                "team": [{"name": "PI", "months_per_year": 6}],
                "objectives": [{"id": "O1", "title": "Core model"}],
                "milestones": [{"id": "M1", "start_month": 1, "end_month": 24, "objectives": ["O1"]}],
            })
            out = root / "out"
            code, stdout, _ = run(["audit", str(doc), "--spec", str(spec_p), "--out", str(out)])
            self.assertEqual(code, 0, stdout)
            for name in ("budget_summary.csv", "trace_matrix.md", "report.json", "report.html"):
                self.assertTrue((out / name).exists(), name)

    def test_missing_and_short_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = write(root, "p.md", "## Background\nToo brief.\n")
            report = gc.audit_proposal(doc, {
                "min_section_words": 10,
                "required_sections": [["Background"], ["Innovation"]],
            })
            codes = {i["code"] for i in report["issues"]}
            self.assertIn("MISSING_SECTION", codes)
            self.assertIn("SECTION_TOO_SHORT", codes)

    def test_budget_sum_and_category_cap_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = write(root, "p.md", "## Budget\n" + ("budget detail " * 15))
            report = gc.audit_proposal(doc, {
                "total_budget": 100.0,
                "category_caps": {"equipment": 0.25},
                "budget_items": [
                    {"name": "GPU", "category": "equipment", "amount": 40.0},
                    {"name": "Staff", "category": "labor", "amount": 50.0},
                ],
            })
            codes = {i["code"] for i in report["issues"]}
            self.assertIn("BUDGET_SUM_MISMATCH", codes)
            self.assertIn("BUDGET_CAP_EXCEEDED", codes)

    def test_negative_budget_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = write(root, "p.md", "# Title\nSome text here.\n")
            report = gc.audit_proposal(doc, {
                "budget_items": [{"name": "Refund", "category": "other", "amount": -5.0}],
            })
            self.assertIn("NEGATIVE_BUDGET_ITEM", [i["code"] for i in report["issues"]])

    def test_prose_budget_mismatch_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = write(root, "p.md", "## Budget\n拟申请总经费 35 万元。\n")
            code, stdout, _ = run([
                "audit", str(doc),
                "--spec", str(write(root, "s.json", {"total_budget": 30.0})),
                "--out", str(root / "out"),
            ])
            self.assertEqual(code, 1, stdout)
            report = json.loads((root / "out" / "report.json").read_text(encoding="utf-8"))
            self.assertEqual([i["code"] for i in report["issues"]], ["BUDGET_TEXT_MISMATCH"])

    def test_person_months_exceeded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = write(root, "p.md", "# Title\nContent.\n")
            report = gc.audit_proposal(doc, {
                "team": [{"name": "Alice", "months_per_year": 13}, {"name": "Bob", "months_per_year": -1}],
            })
            pm_errs = [i for i in report["issues"] if i["code"] == "PERSON_MONTHS_EXCEEDED"]
            self.assertEqual(len(pm_errs), 2)

    def test_objectives_traceability_and_milestone_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = write(root, "p.md", "# Title\nContent.\n")
            report = gc.audit_proposal(doc, {
                "duration_months": 24,
                "objectives": [{"id": "O1", "title": "A"}, {"id": "O2", "title": "B"}],
                "milestones": [{"id": "M1", "start_month": 1, "end_month": 30, "objectives": ["O1", "O9"]}],
            })
            codes = {i["code"] for i in report["issues"]}
            self.assertIn("UNCOVERED_OBJECTIVE", codes)
            self.assertIn("UNKNOWN_OBJECTIVE_REF", codes)
            self.assertIn("MILESTONE_RANGE_INVALID", codes)

    def test_word_limit_and_placeholder_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = "TO" + "DO"
            doc = write(root, "p.md", f"# Plan\n{marker}: finish section. " + ("word " * 30))
            report = gc.audit_proposal(doc, {"max_words": 10})
            codes = {i["code"] for i in report["issues"]}
            self.assertIn("WORD_LIMIT_EXCEEDED", codes)
            self.assertIn("PLACEHOLDER_TEXT", codes)

    def test_html_escaping_and_markdown_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = write(root, "p.md", "## <script>alert(1)</script>\nShort.\n")
            report = gc.audit_proposal(doc, {
                "min_section_words": 20,
                "required_sections": [["<script>alert(1)</script>"]],
                "objectives": [{"id": "O1", "title": "Alpha"}],
            })
            html = gc.render_html(report)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
            self.assertNotIn("<script>alert(1)</script>", html)
            md = gc.render_trace_md(report)
            self.assertIn("UNCOVERED", md)

    def test_csv_budget_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = write(root, "p.md", "# Plan\nBody text.\n")
            report = gc.audit_proposal(doc, {
                "total_budget": 10.0,
                "budget_items": [{"name": "Lab", "category": "testing", "amount": 10.0}],
            })
            csv_text = gc.render_budget_csv(report)
            self.assertIn("100.00%", csv_text)
            self.assertIn("COMPUTED_TOTAL", csv_text)

    def test_invalid_inputs_return_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(run(["audit", str(root / "missing.md")])[0], 2)
            empty = write(root, "empty.md", "   \n")
            self.assertEqual(run(["audit", str(empty)])[0], 2)
            ok = write(root, "ok.md", "# Plan\nSome text.\n")
            bad_spec = write(root, "bad.json", "{bad")
            self.assertEqual(run(["audit", str(ok), "--spec", str(bad_spec)])[0], 2)

    def test_demo_reproduces_expected_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code, stdout, _ = run([
                "audit", str(ROOT / "demo" / "proposal.md"),
                "--spec", str(ROOT / "demo" / "proposal.json"),
                "--out", str(out),
            ])
            self.assertEqual(code, 2, stdout)
            report = json.loads((out / "report.json").read_text(encoding="utf-8"))
            codes = {i["code"] for i in report["issues"]}
            for expected in ("MISSING_SECTION", "BUDGET_SUM_MISMATCH", "BUDGET_CAP_EXCEEDED",
                             "PERSON_MONTHS_EXCEEDED", "UNCOVERED_OBJECTIVE", "UNKNOWN_OBJECTIVE_REF",
                             "BUDGET_TEXT_MISMATCH", "PLACEHOLDER_TEXT", "MILESTONE_RANGE_INVALID"):
                self.assertIn(expected, codes)


if __name__ == "__main__":
    unittest.main()
