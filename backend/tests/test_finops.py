"""Unit tests for LLM FinOps complexity router, downgrade logic, and budget caps."""

import pytest

from app.finops.router import BudgetExceededError, FinOpsRouter


def test_routes_simple_query_to_flash_lite() -> None:
    router = FinOpsRouter(daily_budget_usd=1.0)
    receipt = router.route_and_record(
        clinical_query="Find COPD trials",
        condition_count=1,
        max_cost_usd=0.05,
    )
    assert receipt.tier == "flash-lite"
    assert receipt.savings_pct > 80.0


def test_routes_complex_query_to_pro_and_downgrades_under_tight_cap() -> None:
    router = FinOpsRouter(daily_budget_usd=1.0)
    pro_receipt = router.route_and_record(
        clinical_query="Compare comorbid differential renal biomarker interaction across multi-arm trials",
        condition_count=3,
        max_cost_usd=0.05,
    )
    assert pro_receipt.tier == "pro"
    assert pro_receipt.downgraded_for_budget is False

    downgraded = router.route_and_record(
        clinical_query="Compare comorbid differential renal biomarker interaction across multi-arm trials",
        condition_count=3,
        max_cost_usd=0.001,
    )
    assert downgraded.tier == "flash-lite"
    assert downgraded.downgraded_for_budget is True
    assert downgraded.estimated_cost_usd <= 0.001


def test_raises_budget_exceeded_when_cap_impossible() -> None:
    router = FinOpsRouter(daily_budget_usd=1.0)
    with pytest.raises(BudgetExceededError):
        router.route_and_record(
            clinical_query="COPD trials",
            condition_count=1,
            max_cost_usd=0.00001,
        )
