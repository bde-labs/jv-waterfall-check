from datetime import date
from decimal import Decimal
from typing import Dict, List, Tuple

from .calc import cents, growth, irr_growth, money
from .model import ONE, ZERO, DayResult, Flow, Tier, TierRow

Paid = Tuple[date, str, Decimal, Decimal]


def plain(value: Decimal) -> str:
    return format(value.normalize(), "f")


def merge(flows: List[Flow]) -> List[Flow]:
    merged: Dict[date, Decimal] = {}
    for flow in flows:
        merged[flow.day] = merged.get(flow.day, ZERO) + flow.lp
    return [Flow(day, merged[day], ZERO) for day in sorted(merged)]


def pref_row(tier: Tier, day: date, contributions: List[Flow], paid: List[Paid], remaining: Decimal) -> Tuple[Decimal, Decimal, str]:
    need = [ZERO, ZERO]
    for member in (0, 1):
        owed = sum((growth(c.day, day, tier.rate, tier.accrual, tier.day_count) * (c.gp if member else c.lp) for c in contributions if c.day <= day), ZERO)
        back = sum((growth(p[0], day, tier.rate, tier.accrual, tier.day_count) * p[3 if member else 2] for p in paid if p[1] == "pref"), ZERO)
        need[member] = max(ZERO, owed - back)
    total = need[0] + need[1]
    amount = min(total, remaining)
    gp = cents(amount * need[1] / total) if total > ZERO else ZERO
    return cents(amount), gp, "need lp %s gp %s" % (money(need[0]), money(need[1]))


def catch_row(tier: Tier, day: date, contributions: List[Flow], paid: List[Paid], remaining: Decimal) -> Tuple[Decimal, Decimal, str]:
    distributed = sum((p[2] + p[3] for p in paid), ZERO)
    back = min(sum((c.lp + c.gp for c in contributions if c.day <= day), ZERO), sum((p[2] + p[3] for p in paid if p[1] == "pref"), ZERO))
    promote = sum((p[3] for p in paid if p[1] != "pref"), ZERO)
    profit = distributed - back
    size = max(ZERO, (tier.carry * profit - promote) / (tier.pct - tier.carry))
    amount = min(size, remaining)
    detail = "(%s x P - G) / (%s - %s) = %s with P = %s and G = %s" % (
        plain(tier.carry), plain(tier.pct), plain(tier.carry), money(size), money(profit), money(promote))
    return cents(amount), cents(amount * tier.pct), detail


def irr_row(tier: Tier, day: date, contributions: List[Flow], paid: List[Paid], remaining: Decimal) -> Tuple[Decimal, Decimal, str]:
    owed = sum((irr_growth(c.day, day, tier.rate) * c.lp for c in contributions if c.day <= day), ZERO)
    back = sum((irr_growth(p[0], day, tier.rate) * p[2] for p in paid), ZERO)
    need = max(ZERO, owed - back)
    amount = min(need / tier.pct, remaining)
    gp = cents(amount * (ONE - tier.pct))
    return cents(amount), gp, "LP need at %s is %s" % (plain(tier.rate), money(need))


def run(tiers: List[Tier], contributions: List[Flow], distributions: List[Flow]) -> List[DayResult]:
    paid: List[Paid] = []
    results: List[DayResult] = []
    for event in merge(distributions):
        remaining = event.lp
        rows: List[TierRow] = []
        today: List[Paid] = []
        for number, tier in enumerate(tiers, 1):
            seen = paid + today
            if tier.kind == "split":
                total, gp, detail = remaining, cents(remaining * (ONE - tier.pct)), "residual"
            elif tier.kind == "pref":
                total, gp, detail = pref_row(tier, event.day, contributions, seen, remaining)
            elif tier.kind == "catch_up":
                total, gp, detail = catch_row(tier, event.day, contributions, seen, remaining)
            else:
                total, gp, detail = irr_row(tier, event.day, contributions, seen, remaining)
            remaining -= total
            rows.append(TierRow(number, tier.kind, total - gp, gp, detail))
            today.append((event.day, tier.kind, total - gp, gp))
        paid.extend(today)
        results.append(DayResult(event.day, event.lp, rows))
    return results
