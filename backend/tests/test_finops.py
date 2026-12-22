"""Unit tests for LLM FinOps complexity router, downgrade logic, and budget caps."""

from datetime import date

import pytest

from app.finops.router import BudgetExceededError, FinOpsRouter, estimate_cost


def test_routes_simple_query_to_flash_lite() -> None:
    router = FinOpsRouter(daily_budget_usd=1.0)
    receipt = router.route_and_record(
        clinical_query="Find COPD trials",
        condition_count=1,
        max_cost_usd=0.05,
    )
    assert receipt.tier == "flash-lite"
    assert receipt.savings_pct > 25.0


def test_routes_complex_query_to_flash_and_downgrades_under_tight_cap() -> None:
    router = FinOpsRouter(daily_budget_usd=1.0)
    flash_receipt = router.route_and_record(
        clinical_query="Compare comorbid differential renal biomarker interaction across multi-arm trials",
        condition_count=3,
        max_cost_usd=0.05,
    )
    assert flash_receipt.tier == "flash"
    assert flash_receipt.downgraded_for_budget is False

    downgraded = router.route_and_record(
        clinical_query="Compare comorbid differential renal biomarker interaction across multi-arm trials",
        condition_count=3,
        max_cost_usd=0.003,
    )
    assert downgraded.tier == "flash-lite"
    assert downgraded.downgraded_for_budget is True
    assert downgraded.estimated_cost_usd <= 0.003


def test_raises_budget_exceeded_when_cap_impossible() -> None:
    router = FinOpsRouter(daily_budget_usd=1.0)
    with pytest.raises(BudgetExceededError):
        router.route_and_record(
            clinical_query="COPD trials",
            condition_count=1,
            max_cost_usd=0.00001,
        )


def _route(router: FinOpsRouter):
    return router.route_and_record(clinical_query="COPD trials", condition_count=1, max_cost_usd=0.05)


def test_daily_budget_blocks_then_resets_on_next_utc_day() -> None:
    current = [date(2026, 12, 21)]
    router = FinOpsRouter(daily_budget_usd=0.004, today=lambda: current[0])
    _route(router)
    with pytest.raises(BudgetExceededError):
        _route(router)

    current[0] = date(2026, 12, 22)
    assert router.summary().total_requests == 0
    assert _route(router).cumulative_spend_usd > 0


def test_settle_replaces_estimate_with_actual_usage() -> None:
    router = FinOpsRouter(daily_budget_usd=1.0)
    receipt = _route(router)
    settled = router.settle(receipt, input_tokens=20_000, output_tokens=5_000, completed=True)

    expected = estimate_cost(receipt.tier, 20_000, 5_000)
    assert settled.actual_cost_usd == expected
    assert router.summary().total_cost_usd == pytest.approx(expected)


def test_failed_run_never_settles_below_estimate() -> None:
    router = FinOpsRouter(daily_budget_usd=1.0)
    receipt = _route(router)
    router.settle(receipt, input_tokens=10, output_tokens=1, completed=False)
    assert router.summary().total_cost_usd == pytest.approx(receipt.estimated_cost_usd)
