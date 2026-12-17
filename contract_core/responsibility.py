"""Allowlisted responsibility mapping and exact allocation validation."""

from collections import defaultdict
from decimal import Decimal
from typing import Iterable

from .models import Allocation


EXTERNAL_PARTIES = frozenset({"業主", "總包"})
INTERNAL_PARTIES = frozenset({"工程部", "採購部", "設計部", "工廠", "分判商"})
RESPONSIBILITY_CLASS = {**dict.fromkeys(EXTERNAL_PARTIES, "external"), **dict.fromkeys(INTERNAL_PARTIES, "internal")}


def validate_allocations(allocations: Iterable[Allocation], current_amount: Decimal) -> dict[str, Decimal]:
    if not isinstance(current_amount, Decimal):
        raise ValueError("Current amount must be a Decimal value")
    if not current_amount.is_finite():
        raise ValueError("Current amount must be finite")
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for allocation in allocations:
        if allocation.responsibility_party not in RESPONSIBILITY_CLASS:
            raise ValueError(f"Unknown responsibility party: {allocation.responsibility_party}")
        if not isinstance(allocation.amount, Decimal):
            raise ValueError("Allocation amounts must be Decimal values")
        if not allocation.amount.is_finite():
            raise ValueError("Allocation amounts must be finite")
        totals[allocation.responsibility_party] += allocation.amount
    if sum(totals.values(), Decimal("0")) != current_amount:
        raise ValueError("Responsibility allocations must equal the current contract amount")
    return dict(totals)


def summarize_allocations(allocations: dict[str, Decimal]) -> dict[str, Decimal]:
    result = {"external": Decimal("0"), "internal": Decimal("0")}
    for party, amount in allocations.items():
        if not isinstance(amount, Decimal):
            raise ValueError("Allocation amounts must be Decimal values")
        if not amount.is_finite():
            raise ValueError("Allocation amounts must be finite")
        try:
            result[RESPONSIBILITY_CLASS[party]] += amount
        except KeyError as exc:
            raise ValueError(f"Unknown responsibility party: {party}") from exc
    return result
