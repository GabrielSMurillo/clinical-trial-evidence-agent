"""LLM FinOps complexity router, per-request cost caps, and cumulative spend ledger."""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas import FinOpsReceipt, FinOpsSummary, ModelTier

# Illustrative list pricing (USD per 1M input / output tokens) for FinOps telemetry
MODEL_PRICING: dict[ModelTier, tuple[str, float, float]] = {
    "flash-lite": ("gemini-2.5-flash-lite", 0.10, 0.40),
    "flash": ("gemini-2.5-flash", 0.30, 2.50),
    "pro": ("gemini-2.5-pro", 1.25, 10.00),
}

TIER_ORDER: list[ModelTier] = ["pro", "flash", "flash-lite"]


class BudgetExceededError(RuntimeError):
    """Raised when even the lowest-cost model tier exceeds the request or daily cost cap."""


@dataclass
class _FinOpsLedger:
    total_requests: int = 0
    total_cost_usd: float = 0.0
    baseline_pro_cost_usd: float = 0.0
    by_tier: dict[str, int] | None = None

    def __post_init__(self) -> None:
        if self.by_tier is None:
            self.by_tier = {"flash-lite": 0, "flash": 0, "pro": 0}


def estimate_cost(tier: ModelTier, input_tokens: int, output_tokens: int) -> float:
    _, in_rate, out_rate = MODEL_PRICING[tier]
    return round((input_tokens / 1_000_000) * in_rate + (output_tokens / 1_000_000) * out_rate, 6)


def estimate_tokens(text: str, output_target: int = 450) -> tuple[int, int]:
    # ~4 chars per token plus fixed system/tool context overhead
    input_tokens = max(250, int(len(text) / 4) + 900)
    return input_tokens, output_target


class FinOpsRouter:
    """Routes clinical triage workloads across Gemini tiers while enforcing cost caps."""

    def __init__(self, daily_budget_usd: float = 5.00) -> None:
        self.daily_budget_usd = daily_budget_usd
        self._ledger = _FinOpsLedger()

    def _choose_ideal_tier(self, query: str, condition_count: int) -> tuple[ModelTier, str]:
        low_q = query.lower()
        complex_signals = ["comorbid", "differential", "renal", "biomarker", "interaction", "compare", "multi-"]
        hits = sum(1 for sig in complex_signals if sig in low_q)
        if hits >= 2 or len(query) > 400 or condition_count >= 3:
            return "pro", "Complex multi-criterion clinical triage routed to Pro tier."
        if hits == 1 or len(query) > 120 or condition_count >= 2:
            return "flash", "Standard multi-step eligibility triage routed to Flash tier."
        return "flash-lite", "Focused single-condition lookup routed to Flash-Lite tier."

    def route_and_record(
        self,
        *,
        clinical_query: str,
        condition_count: int,
        max_cost_usd: float,
    ) -> FinOpsReceipt:
        input_tokens, output_tokens = estimate_tokens(clinical_query)
        baseline_pro_cost = estimate_cost("pro", input_tokens, output_tokens)

        ideal_tier, reason = self._choose_ideal_tier(clinical_query, condition_count)
        start_idx = TIER_ORDER.index(ideal_tier)

        selected_tier: ModelTier | None = None
        selected_cost = 0.0
        downgraded = False

        for candidate in TIER_ORDER[start_idx:]:
            cost = estimate_cost(candidate, input_tokens, output_tokens)
            if cost <= max_cost_usd and (self._ledger.total_cost_usd + cost) <= self.daily_budget_usd:
                selected_tier = candidate
                selected_cost = cost
                downgraded = candidate != ideal_tier
                break

        if selected_tier is None:
            min_cost = estimate_cost("flash-lite", input_tokens, output_tokens)
            raise BudgetExceededError(
                f"FinOps cost cap exceeded: minimum estimated cost (${min_cost:.6f}) exceeds "
                f"request cap (${max_cost_usd:.6f}) or remaining daily budget "
                f"(${max(0.0, self.daily_budget_usd - self._ledger.total_cost_usd):.4f})."
            )

        if downgraded:
            reason = (
                f"Downgraded from {ideal_tier} to {selected_tier} to satisfy "
                f"max_cost_usd=${max_cost_usd:.6f}."
            )

        self._ledger.total_requests += 1
        self._ledger.total_cost_usd = round(self._ledger.total_cost_usd + selected_cost, 6)
        self._ledger.baseline_pro_cost_usd = round(
            self._ledger.baseline_pro_cost_usd + baseline_pro_cost, 6
        )
        assert self._ledger.by_tier is not None
        self._ledger.by_tier[selected_tier] += 1

        savings_pct = (
            round(max(0.0, (1.0 - (selected_cost / baseline_pro_cost)) * 100.0), 1)
            if baseline_pro_cost > 0
            else 0.0
        )

        return FinOpsReceipt(
            selected_model=MODEL_PRICING[selected_tier][0],
            tier=selected_tier,
            routing_reason=reason,
            estimated_input_tokens=input_tokens,
            estimated_output_tokens=output_tokens,
            estimated_cost_usd=selected_cost,
            max_cost_usd=max_cost_usd,
            downgraded_for_budget=downgraded,
            baseline_pro_cost_usd=baseline_pro_cost,
            savings_pct=savings_pct,
            cumulative_spend_usd=self._ledger.total_cost_usd,
        )

    def summary(self) -> FinOpsSummary:
        total_savings = round(
            max(0.0, self._ledger.baseline_pro_cost_usd - self._ledger.total_cost_usd), 6
        )
        pct = (
            round((total_savings / self._ledger.baseline_pro_cost_usd) * 100.0, 1)
            if self._ledger.baseline_pro_cost_usd > 0
            else 0.0
        )
        return FinOpsSummary(
            total_requests=self._ledger.total_requests,
            total_cost_usd=self._ledger.total_cost_usd,
            baseline_pro_cost_usd=self._ledger.baseline_pro_cost_usd,
            total_savings_usd=total_savings,
            overall_savings_pct=pct,
            daily_budget_usd=self.daily_budget_usd,
            remaining_budget_usd=round(max(0.0, self.daily_budget_usd - self._ledger.total_cost_usd), 6),
            by_tier=dict(self._ledger.by_tier or {}),
        )
