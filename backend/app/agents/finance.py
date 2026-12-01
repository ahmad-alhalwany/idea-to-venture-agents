"""
Deterministic business-case maths
=================================

LLM proposes assumptions; Python owns revenue / cost / break-even.

Break-even (month m):
  sum(revenue[1..m]) - sum(monthly_costs[1..m]) >= sum(one_time costs)

Horizon: 36 months. If never reached → label + reason.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Sequence

HORIZON_MONTHS = 36


@dataclass(frozen=True)
class CostLine:
    name: str
    amount_eur: float
    source: str  # owner | market | assumption
    cost_type: str  # one_time | monthly


@dataclass(frozen=True)
class FinanceComputation:
    total_one_time_eur: float
    monthly_cost_eur: float
    revenue_yr1_eur: float
    total_cost_yr1_eur: float
    monthly_revenue: list[float]
    break_even_months: int | None
    break_even_label: str
    not_reached_reason: str | None
    estimated_cost_eur: str
    estimated_revenue_yr1: str
    key_assumptions: list[str]
    horizon_months: int = HORIZON_MONTHS

    def as_dict(self) -> dict:
        return asdict(self)


def _fmt_eur(value: float) -> str:
    return f"€{value:,.0f}"


def _extend_customers(customers_by_month: Sequence[int], horizon: int) -> list[int]:
    """Pad with last known headcount (or 0) out to horizon; truncate if longer."""
    seq = [max(0, int(c)) for c in customers_by_month]
    if not seq:
        return [0] * horizon
    if len(seq) >= horizon:
        return seq[:horizon]
    last = seq[-1]
    return seq + [last] * (horizon - len(seq))


def compute_finance(
    *,
    price_per_month: float,
    price_source: str,
    customers_by_month: Sequence[int],
    cost_items: Sequence[CostLine],
    horizon_months: int = HORIZON_MONTHS,
) -> FinanceComputation:
    if price_per_month <= 0:
        raise ValueError("price_per_month must be > 0")
    if not cost_items:
        raise ValueError("cost_items must not be empty")
    for c in cost_items:
        if c.cost_type not in ("one_time", "monthly"):
            raise ValueError(f"invalid cost_type: {c.cost_type}")

    customers = _extend_customers(customers_by_month, horizon_months)
    one_time = float(
        sum(max(0.0, c.amount_eur) for c in cost_items if c.cost_type == "one_time")
    )
    monthly_cost = float(
        sum(max(0.0, c.amount_eur) for c in cost_items if c.cost_type == "monthly")
    )

    monthly_rev = [c * float(price_per_month) for c in customers]
    revenue_yr1 = float(sum(monthly_rev[:12]))
    total_cost_yr1 = one_time + monthly_cost * 12

    cum_rev = 0.0
    cum_monthly_cost = 0.0
    break_even: int | None = None
    for i, rev in enumerate(monthly_rev, start=1):
        cum_rev += rev
        cum_monthly_cost += monthly_cost
        net = cum_rev - cum_monthly_cost
        if break_even is None and net + 1e-9 >= one_time:
            break_even = i

    not_reached_reason: str | None = None
    if break_even is None:
        # Steady-state check using last month in horizon
        last_rev = monthly_rev[-1] if monthly_rev else 0.0
        if monthly_cost > last_rev + 1e-9:
            not_reached_reason = (
                f"monthly costs ({_fmt_eur(monthly_cost)}) > "
                f"monthly revenue ({_fmt_eur(last_rev)})"
            )
        else:
            not_reached_reason = (
                f"cumulative net did not cover one-time costs "
                f"({_fmt_eur(one_time)}) within {horizon_months} months"
            )
        break_even_label = (
            f"not reached within {horizon_months} months ({not_reached_reason})"
        )
    else:
        break_even_label = f"{break_even} months"

    assumptions = [
        f"price_per_month={_fmt_eur(price_per_month)}/mo (source={price_source})",
        f"customers_by_month(input)={list(customers_by_month)} → horizon={horizon_months}",
    ]
    for c in cost_items:
        assumptions.append(
            f"cost:{c.name}={_fmt_eur(c.amount_eur)} "
            f"type={c.cost_type} (source={c.source})"
        )

    return FinanceComputation(
        total_one_time_eur=one_time,
        monthly_cost_eur=monthly_cost,
        revenue_yr1_eur=revenue_yr1,
        total_cost_yr1_eur=total_cost_yr1,
        monthly_revenue=monthly_rev,
        break_even_months=break_even,
        break_even_label=break_even_label,
        not_reached_reason=not_reached_reason,
        estimated_cost_eur=_fmt_eur(total_cost_yr1),
        estimated_revenue_yr1=_fmt_eur(revenue_yr1),
        key_assumptions=assumptions,
        horizon_months=horizon_months,
    )


def validate_price_against_owner(
    *,
    price_per_month: float,
    owner_stated_price_eur: float | None,
) -> str | None:
    """Return a conflict message if LLM price disagrees with owner-stated price."""
    if owner_stated_price_eur is None:
        return None
    if abs(float(price_per_month) - float(owner_stated_price_eur)) > 0.009:
        return (
            f"price conflict: model price_per_month={price_per_month:g} "
            f"!= owner-stated €{owner_stated_price_eur:g}/mo"
        )
    return None


def _owner_said(amount: float, owner_amounts: Sequence[float]) -> bool:
    return any(abs(amount - a) <= max(0.01, 0.01 * a) for a in owner_amounts)


def verify_owner_sources(
    *,
    price_per_month: float,
    price_source: str,
    cost_items: Sequence[CostLine],
    owner_amounts: Sequence[float],
) -> tuple[str, list[CostLine], list[str]]:
    """The LLM may only label a number source=owner if the owner actually wrote it
    (within 1%); otherwise it is relabelled 'assumption'. Returns the corrected
    price_source, cost lines, and a human-readable list of what was downgraded."""
    downgrades: list[str] = []
    if price_source == "owner" and not _owner_said(price_per_month, owner_amounts):
        price_source = "assumption"
        downgrades.append(f"price {_fmt_eur(price_per_month)}/mo: not stated by owner → assumption")
    checked: list[CostLine] = []
    for c in cost_items:
        if c.source == "owner" and not _owner_said(c.amount_eur, owner_amounts):
            downgrades.append(f"cost {c.name} {_fmt_eur(c.amount_eur)}: not stated by owner → assumption")
            c = CostLine(name=c.name, amount_eur=c.amount_eur, source="assumption", cost_type=c.cost_type)
        checked.append(c)
    return price_source, checked, downgrades
