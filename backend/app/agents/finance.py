"""
Deterministic business-case maths
=================================

Priority #3 (LLM quality) + #4 (Operations):
    The LLM proposes assumptions; Python owns revenue / cost / break-even.
    The Critic (and humans) can re-check the arithmetic without trusting the model.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class CostLine:
    name: str
    amount_eur: float
    source: str  # owner | market | assumption


@dataclass(frozen=True)
class FinanceComputation:
    total_cost_eur: float
    revenue_yr1_eur: float
    monthly_revenue: list[float]
    break_even_months: int | None  # None = not reached within the customer horizon
    estimated_cost_eur: str
    estimated_revenue_yr1: str
    key_assumptions: list[str]


def _fmt_eur(value: float) -> str:
    return f"€{value:,.0f}"


def compute_finance(
    *,
    price_per_month: float,
    price_source: str,
    customers_by_month: Sequence[int],
    cost_items: Sequence[CostLine],
) -> FinanceComputation:
    """
    Model (intentionally simple and auditable):
      - Monthly revenue[m] = customers[m] * price_per_month
      - Total cost = sum(cost_items) treated as costs that must be covered
        before break-even (upfront / year-1 pool)
      - Break-even = first month where cumulative revenue >= total cost
    """
    if price_per_month <= 0:
        raise ValueError("price_per_month must be > 0")
    if not customers_by_month:
        raise ValueError("customers_by_month must not be empty")
    if not cost_items:
        raise ValueError("cost_items must not be empty")

    total_cost = float(sum(max(0.0, c.amount_eur) for c in cost_items))
    monthly = [max(0, int(c)) * float(price_per_month) for c in customers_by_month]
    revenue_yr1 = float(sum(monthly))

    cum = 0.0
    break_even: int | None = None
    for i, rev in enumerate(monthly, start=1):
        cum += rev
        if break_even is None and cum + 1e-9 >= total_cost:
            break_even = i

    assumptions = [
        f"price_per_month={_fmt_eur(price_per_month)}/mo (source={price_source})",
        f"customers_by_month={list(customers_by_month)}",
    ]
    for c in cost_items:
        assumptions.append(
            f"cost:{c.name}={_fmt_eur(c.amount_eur)} (source={c.source})"
        )

    return FinanceComputation(
        total_cost_eur=total_cost,
        revenue_yr1_eur=revenue_yr1,
        monthly_revenue=monthly,
        break_even_months=break_even,
        estimated_cost_eur=_fmt_eur(total_cost),
        estimated_revenue_yr1=_fmt_eur(revenue_yr1),
        key_assumptions=assumptions,
    )
