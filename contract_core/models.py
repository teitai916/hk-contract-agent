"""Deterministic domain models for stage-one subcontract processing."""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any


class PricingContractType(str, Enum):
    LUMP_SUM = "總價承包"
    RE_MEASUREMENT = "重新計量"
    UNIT_RATE = "純單價承包"


class ApprovalStatus(str, Enum):
    APPROVED = "approved"
    PENDING = "pending"
    RETURNED = "returned"
    CANCELLED = "cancelled"
    DRAFT = "draft"


@dataclass(frozen=True)
class Allocation:
    responsibility_party: str
    amount: Decimal


@dataclass(frozen=True)
class HistoricalAmount:
    contract_number: str
    amount: Decimal
    status: ApprovalStatus
    internal_amount: Decimal | None = None
    external_amount: Decimal | None = None


@dataclass(frozen=True)
class AmountSummary:
    currency: str
    current_amount: Decimal
    approved_historical_amount: Decimal
    cumulative_amount: Decimal
    exceeds_threshold: bool
    current_internal_amount: Decimal | None = None
    current_external_amount: Decimal | None = None
    cumulative_internal_amount: Decimal = Decimal("0")
    cumulative_external_amount: Decimal = Decimal("0")
    approved_historical_internal_amount: Decimal = Decimal("0")
    approved_historical_external_amount: Decimal = Decimal("0")
    has_internal_responsibility: bool = False
    site_manager_approval_required: bool = False


@dataclass
class CaseInput:
    contract_number: str
    initiator: str
    site_code: str
    subcontractor: str
    work_category: str
    particulars: dict[int, Any] = field(default_factory=dict)
    pricing_contract_type: PricingContractType | None = None


@dataclass(frozen=True)
class ParticularsDraft:
    items: dict[int, Any]
    missing_items: tuple[int, ...]
    warnings: tuple[str, ...]
