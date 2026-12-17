"""Exact current and approved-history amount calculations."""

from decimal import Decimal
from typing import Iterable

from .models import AmountSummary, HistoricalAmount


THRESHOLD = Decimal("50000")


def summarize_amounts(
    contract_number: str,
    current_amount: Decimal,
    history: Iterable[HistoricalAmount],
    currency: str = "HKD",
    current_internal_amount: Decimal | None = None,
    current_external_amount: Decimal | None = None,
    has_internal_responsibility: bool | None = None,
    work_category: str | None = None,
) -> AmountSummary:
    if not isinstance(current_amount, Decimal):
        raise ValueError("All amount inputs must be Decimal values")
    if current_internal_amount is None or current_external_amount is None:
        raise ValueError("Current internal and external amounts are required")
    values = (current_amount, current_internal_amount, current_external_amount)
    if any(not isinstance(value, Decimal) for value in values):
        raise ValueError("All amount inputs must be Decimal values")
    if any(not value.is_finite() for value in values):
        raise ValueError("All amount inputs must be finite")
    if current_internal_amount + current_external_amount != current_amount:
        raise ValueError("Current internal and external amounts must equal the current total")
    records = list(history)
    for record in records:
        if record.internal_amount is None or record.external_amount is None:
            raise ValueError("Historical internal and external amounts are required")
        record_values = (record.amount, record.internal_amount, record.external_amount)
        if any(not isinstance(value, Decimal) for value in record_values):
            raise ValueError("Historical amounts must be Decimal values")
        if any(not value.is_finite() for value in record_values):
            raise ValueError("Historical amounts must be finite")
        if record.internal_amount + record.external_amount != record.amount:
            raise ValueError("Historical internal and external amounts must equal the historical total")
    approved_records = [
        record for record in records
        if record.contract_number == contract_number and record.status.value == "approved"
    ]
    approved = sum((record.amount for record in approved_records), Decimal("0"))
    approved_internal = sum((record.internal_amount for record in approved_records), Decimal("0"))
    approved_external = sum((record.external_amount for record in approved_records), Decimal("0"))
    cumulative = approved + current_amount
    has_internal = (current_internal_amount != 0) if has_internal_responsibility is None else has_internal_responsibility
    requires_manager = work_category == "B" and cumulative > THRESHOLD and has_internal
    return AmountSummary(
        currency, current_amount, approved, cumulative, cumulative > THRESHOLD,
        current_internal_amount, current_external_amount,
        approved_internal + current_internal_amount,
        approved_external + current_external_amount,
        approved_internal, approved_external,
        has_internal, requires_manager,
    )
