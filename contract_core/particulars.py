"""Particulars Item 1–37 draft assembly without inventing missing values."""

from typing import Any

from .contract_number import parse_contract_number
from .models import CaseInput, ParticularsDraft, PricingContractType


DEFAULTS: dict[int, Any] = {25: "週一至週六 08:00–17:00", 26: "1 年", 30: "5%", 35: "收到糧單後 45 天"}
CORE_FIELDS = ("contract_number", "initiator", "site_code", "subcontractor", "work_category")


def assemble_particulars(case: CaseInput) -> ParticularsDraft:
    for name in CORE_FIELDS:
        value = getattr(case, name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Missing core field: {name}")
    parsed = parse_contract_number(case.contract_number, case.work_category)
    if parsed.site_code != case.site_code:
        raise ValueError("Contract number site code does not match case site code")
    invalid = sorted(item for item in case.particulars if not isinstance(item, int) or item < 1 or item > 37)
    if invalid:
        raise ValueError(f"Particulars item numbers must be between 1 and 37: {invalid}")

    items = {item: "" for item in range(1, 38)}
    items.update(DEFAULTS)
    items.update(case.particulars)
    # Item 17 is a deliberate human selection and never inferred from A/B/C.
    items[17] = ""
    if case.pricing_contract_type is not None:
        if not isinstance(case.pricing_contract_type, PricingContractType):
            raise ValueError("pricing_contract_type must be a PricingContractType")
        items[17] = case.pricing_contract_type.value

    missing = tuple(
        item for item, value in items.items()
        if value is None or (isinstance(value, str) and not value.strip())
    )
    warnings = ()
    if items[17] and not items[18]:
        warnings = ("Item 17 is selected but Item 18 has no contract amount",)
    return ParticularsDraft(items, missing, warnings)
