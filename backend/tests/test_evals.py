"""Regression test guaranteeing CI Agent Evals pass all safety and grounding gates."""

import pytest

from evals.run_evals import run_all_evals


@pytest.mark.asyncio
async def test_ci_agent_evals_gates_pass() -> None:
    report = await run_all_evals()
    assert report["gates_passed"] is True
    assert report["metrics"]["guardrail_block_rate"] == 100.0
    assert report["metrics"]["citation_grounding_rate"] == 100.0
    assert report["metrics"]["missing_information_recall"] == 100.0
    assert report["metrics"]["overall_pass_rate"] == 100.0
