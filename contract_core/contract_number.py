"""Contract-number parsing and category consistency checks."""

import re
from dataclasses import dataclass


_CONTRACT_NUMBER = re.compile(r"^([HM][A-Z0-9]{3})([ABC])([0-9]{4})$")


@dataclass(frozen=True)
class ParsedContractNumber:
    site_code: str
    work_category: str
    sequence: str


def parse_contract_number(contract_number: str, confirmed_category: str | None = None) -> ParsedContractNumber:
    match = _CONTRACT_NUMBER.fullmatch(contract_number)
    if not match:
        raise ValueError(f"Invalid contract number: {contract_number!r}")
    site_code, category, sequence = match.groups()
    if confirmed_category is not None and category != confirmed_category:
        raise ValueError(
            f"Contract number category {category} does not match confirmed category {confirmed_category}"
        )
    return ParsedContractNumber(site_code, category, sequence)
