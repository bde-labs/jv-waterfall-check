from datetime import date
from decimal import Decimal, getcontext
from typing import Dict, List, NamedTuple, Optional

getcontext().prec = 50
D = Decimal
ZERO = D(0)
ONE = D(1)
CENT = D("0.01")
TOLERANCE = D("0.01")
MAX_FILE_BYTES = 200000
MAX_DEALS = 50
MAX_FLOWS = 60
MAX_STATED = 500
STRUCTURES = ("european", "american_naive")
ACCRUALS = ("simple", "compound_anniversary", "compound_exponent", "compound_quarterly", "compound_daily")
DAY_COUNTS = ("act365", "30_360")
TIER_TYPES = ("pref", "catch_up", "irr_split", "split")


class InputError(Exception):
    pass


class Tier(NamedTuple):
    kind: str
    rate: Decimal
    accrual: str
    day_count: str
    pct: Decimal
    carry: Decimal


class Flow(NamedTuple):
    day: date
    lp: Decimal
    gp: Decimal


class Deal(NamedTuple):
    id: str
    contributions: List[Flow]
    distributions: List[Flow]


class Stated(NamedTuple):
    deal: str
    day: date
    tiers: List[Flow]


class Terms(NamedTuple):
    structure: str
    tiers: List[Tier]


class Document(NamedTuple):
    terms: Terms
    deals: List[Deal]
    stated: List[Stated]


class Finding(NamedTuple):
    file: str
    deal: str
    day: str
    check: str
    severity: str
    message: str


class TierRow(NamedTuple):
    index: int
    kind: str
    lp: Decimal
    gp: Decimal
    detail: str


class DayResult(NamedTuple):
    day: date
    total: Decimal
    rows: List[TierRow]
