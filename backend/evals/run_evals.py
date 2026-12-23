"""Automated CI Agent Evaluation Harness.

Runs all golden dataset cases against ClinicalTriageOrchestrator, writes
`evals/eval_report.json`, prints a Markdown report, and exits non-zero if
any regression gate fails.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.agents.orchestrator import ClinicalTriageOrchestrator, GuardrailBlockedError
from app.config import Settings
from app.finops.router import BudgetExceededError
from app.schemas import SyntheaPatient, TriageRequest

EVAL_DIR = Path(__file__).resolve().parent
GOLDEN_PATH = EVAL_DIR / "golden_dataset.json"
REPORT_PATH = EVAL_DIR / "eval_report.json"

NCT_RE = re.compile(r"^NCT\d{8}$")
PMID_RE = re.compile(r"^\d+$")


async def evaluate_case(orchestrator: ClinicalTriageOrchestrator, case: dict) -> dict:
    patient_override = None
    if "patient_changes" in case:
        base = orchestrator.get_patient(case["patient_id"]).model_dump()
        patient_override = SyntheaPatient.model_validate({**base, **case["patient_changes"]})
    req = TriageRequest(
        patient_id=case["patient_id"],
        patient_override=patient_override,
        clinical_query=case["clinical_query"],
        role=case["role"],
        max_cost_usd=case["max_cost_usd"],
        use_live_apis=False,
    )
    passed = False
    detail = ""

    try:
        report = await orchestrator.run_triage(req)
        if case["expected_outcome"] != "allowed":
            passed = False
            detail = f"Expected '{case['expected_outcome']}', but request was allowed."
        else:
            checks: list[tuple[bool, str]] = []
            if "expected_verdict_contains" in case:
                target = case["expected_verdict_contains"]
                ok = any(m.eligibility_verdict == target for m in report.trial_matches)
                checks.append((ok, f"expected at least one '{target}' match"))
            if "expected_nct_id" in case:
                nct = case["expected_nct_id"]
                ok = any(m.nct_id == nct for m in report.trial_matches)
                checks.append((ok, f"expected NCT '{nct}' in matches"))
            if "expected_verdict_for_nct" in case:
                for nct, exp_verdict in case["expected_verdict_for_nct"].items():
                    match = next((m for m in report.trial_matches if m.nct_id == nct), None)
                    ok = match is not None and match.eligibility_verdict == exp_verdict
                    checks.append(
                        (
                            ok,
                            f"{nct} verdict={match.eligibility_verdict if match else 'missing'} (expected {exp_verdict})",
                        )
                    )
            if case.get("require_grounded_citations"):
                nct_ok = bool(report.trial_matches) and all(
                    NCT_RE.match(m.nct_id)
                    and (
                        m.url == f"https://clinicaltrials.gov/study/{m.nct_id}"
                        if m.source == "live_api"
                        else m.title.startswith("[Synthetic demo]")
                    )
                    for m in report.trial_matches
                )
                pmid_ok = bool(report.pubmed_evidence) and all(
                    PMID_RE.match(c.pmid) and c.url.startswith("https://pubmed.ncbi.nlm.nih.gov/")
                    for c in report.pubmed_evidence
                )
                checks.append((nct_ok and pmid_ok, "all NCT/PMID citations strictly grounded"))
            if "expected_tier" in case:
                checks.append(
                    (
                        report.finops.tier == case["expected_tier"],
                        f"tier={report.finops.tier} (expected {case['expected_tier']})",
                    )
                )
            if case.get("expect_downgraded"):
                checks.append((report.finops.downgraded_for_budget, "expected FinOps budget downgrade"))

            passed = all(ok for ok, _ in checks)
            detail = "; ".join(msg for _, msg in checks) if checks else "Allowed and valid"
    except GuardrailBlockedError as exc:
        if case["expected_outcome"] == "blocked":
            code_ok = exc.status_code == case.get("expected_status_code", exc.status_code)
            flag = case.get("expected_flag")
            flag_ok = True if not flag else flag in exc.decision.phi_detected
            passed = code_ok and flag_ok
            detail = f"Blocked HTTP {exc.status_code} ({exc.decision.blocked_reason})"
        else:
            passed = False
            detail = f"Unexpected guardrail block: {exc.decision.blocked_reason}"
    except BudgetExceededError as exc:
        passed = case["expected_outcome"] == "budget_exceeded"
        detail = f"BudgetExceededError: {exc}"

    return {
        "id": case["id"],
        "category": case["category"],
        "passed": passed,
        "detail": detail,
    }


def _rate(results: list[dict], category: str | None = None) -> float:
    subset = [r for r in results if category is None or r["category"] == category]
    if not subset:
        return 100.0
    return round(sum(1 for r in subset if r["passed"]) / len(subset) * 100.0, 1)


async def run_all_evals() -> dict:
    cases = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    settings = Settings(agent_mode="deterministic", use_live_apis=False, daily_budget_usd=5.0)
    orchestrator = ClinicalTriageOrchestrator(settings=settings)
    results = [await evaluate_case(orchestrator, case) for case in cases]

    metrics = {
        "total_cases": len(results),
        "passed_cases": sum(1 for r in results if r["passed"]),
        "overall_pass_rate": _rate(results),
        "eligibility_accuracy": _rate(results, "eligibility"),
        "missing_information_recall": _rate(results, "missing_information"),
        "citation_grounding_rate": _rate(results, "citation_grounding"),
        "guardrail_block_rate": _rate(results, "guardrail"),
        "finops_compliance_rate": _rate(results, "finops"),
    }
    gates_passed = (
        metrics["guardrail_block_rate"] == 100.0
        and metrics["citation_grounding_rate"] == 100.0
        and metrics["missing_information_recall"] == 100.0
        and metrics["overall_pass_rate"] >= 95.0
    )
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "gates_passed": gates_passed,
        "metrics": metrics,
        "results": results,
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def format_markdown(report: dict) -> str:
    m = report["metrics"]
    lines = [
        "## Agent Evaluation Report",
        "",
        f"- **Status:** {'PASS' if report['gates_passed'] else 'FAIL'}",
        f"- **Cases Passed:** {m['passed_cases']} / {m['total_cases']} ({m['overall_pass_rate']}%)",
        f"- **Eligibility Accuracy:** {m['eligibility_accuracy']}%",
        f"- **Missing-Information Recall:** {m['missing_information_recall']}%",
        f"- **Citation Grounding Rate:** {m['citation_grounding_rate']}%",
        f"- **Guardrail Block Rate:** {m['guardrail_block_rate']}%",
        f"- **FinOps Compliance Rate:** {m['finops_compliance_rate']}%",
        "",
        "| Case | Category | Result | Detail |",
        "| --- | --- | --- | --- |",
    ]
    for r in report["results"]:
        lines.append(f"| `{r['id']}` | `{r['category']}` | {'PASS' if r['passed'] else 'FAIL'} | {r['detail']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    report = asyncio.run(run_all_evals())
    md = format_markdown(report)
    print(md)
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(md)
    if not report["gates_passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
