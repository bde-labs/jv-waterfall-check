import json
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Tuple

from .model import (
    ACCRUALS, CENT, DAY_COUNTS, MAX_DEALS, MAX_FLOWS, MAX_STATED, ONE, STRUCTURES, TIER_TYPES, ZERO,
    Deal, Document, Flow, InputError, Stated, Terms, Tier,
)

NUMBER_CHARS = "0123456789."
ID_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_."
TIER_KEYS = {
    "pref": ("type", "rate", "accrual", "day_count"),
    "catch_up": ("type", "gp_share", "carry"),
    "irr_split": ("type", "rate", "lp_pct"),
    "split": ("type", "lp_pct"),
}


def number(value: Any, label: str, signed: bool = False) -> Decimal:
    text = value[1:] if signed and isinstance(value, str) and value.startswith("-") else value
    if not isinstance(text, str) or not text or any(c not in NUMBER_CHARS for c in text) or text.count(".") > 1 or len(text) > 20:
        raise InputError("%s must be a decimal string such as 100000.00" % label)
    if isinstance(value, str) and value.startswith("-") and not signed:
        raise InputError("%s must not be negative" % label)
    try:
        return Decimal(str(value))
    except InvalidOperation:
        raise InputError("%s is not a number" % label)


def money_amount(value: Any, label: str, signed: bool = False) -> Decimal:
    result = number(value, label, signed)
    scaled = result * 100
    if scaled != scaled.to_integral_value():
        raise InputError("%s must be in whole cents" % label)
    return result.quantize(CENT)


def fraction(value: Any, label: str) -> Decimal:
    result = number(value, label)
    if result > ONE:
        raise InputError("%s must be from 0 to 1" % label)
    return result


def need(raw: Dict[str, Any], key: str) -> Any:
    if key not in raw:
        raise InputError("missing required key %s" % key)
    return raw[key]


def day_of(value: Any, label: str) -> date:
    if not isinstance(value, str) or len(value) != 10:
        raise InputError("%s must be an ISO date such as 2026-01-01" % label)
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise InputError("%s is not a valid date" % label)


def only_keys(raw: Any, allowed: Tuple[str, ...], label: str) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise InputError("%s must be an object" % label)
    for key in raw:
        if key not in allowed:
            raise InputError("unknown key %s in %s" % (key, label))
    return raw


def items(raw: Any, label: str, low: int, high: int) -> List[Any]:
    if not isinstance(raw, list) or not low <= len(raw) <= high:
        raise InputError("%s must be a list of %d to %d entries" % (label, low, high))
    return raw


def parse_tier(raw: Any, position: int) -> Tier:
    label = "tiers[%d]" % position
    if not isinstance(raw, dict) or raw.get("type") not in TIER_TYPES:
        raise InputError("%s needs a type of %s" % (label, ", ".join(TIER_TYPES)))
    kind = raw["type"]
    row = only_keys(raw, TIER_KEYS[kind], label)
    rate, accrual, day_count, pct, carry = ZERO, "", "", ZERO, ZERO
    if kind in ("pref", "irr_split"):
        rate = fraction(need(row, "rate"), label + ".rate")
    if kind == "pref":
        accrual, day_count = need(row, "accrual"), need(row, "day_count")
        if accrual not in ACCRUALS:
            raise InputError("unknown accrual %s (use %s)" % (accrual, ", ".join(ACCRUALS)))
        if day_count not in DAY_COUNTS:
            raise InputError("unknown day_count %s (use %s)" % (day_count, ", ".join(DAY_COUNTS)))
    if kind in ("irr_split", "split"):
        pct = fraction(need(row, "lp_pct"), label + ".lp_pct")
        if kind == "irr_split" and pct == ZERO:
            raise InputError("%s.lp_pct must be above 0" % label)
    if kind == "catch_up":
        pct, carry = fraction(need(row, "gp_share"), label + ".gp_share"), fraction(need(row, "carry"), label + ".carry")
        if pct <= carry:
            raise InputError("%s: the catch-up cannot complete because gp_share must be above carry" % label)
    return Tier(kind, rate, str(accrual), str(day_count), pct, carry)


def parse_terms(raw: Any) -> Terms:
    terms = only_keys(raw, ("structure", "tiers"), "terms")
    structure = need(terms, "structure")
    if structure not in STRUCTURES:
        raise InputError("unknown structure %s (use %s)" % (structure, ", ".join(STRUCTURES)))
    tiers = [parse_tier(t, i + 1) for i, t in enumerate(items(need(terms, "tiers"), "terms.tiers", 1, 10))]
    kinds = [t.kind for t in tiers]
    if kinds.count("pref") > 1 or kinds.count("catch_up") > 1:
        raise InputError("terms.tiers may hold at most one pref tier and one catch_up tier")
    if "split" in kinds[:-1]:
        raise InputError("a split tier must be the last tier")
    if kinds[-1] != "split":
        raise InputError("the last tier must be a split tier")
    return Terms(str(structure), tiers)


def parse_flows(raw: Any, label: str, second: str) -> List[Flow]:
    flows: List[Flow] = []
    for i, entry in enumerate(items(raw, label, 1, MAX_FLOWS)):
        keys = ("date", "lp", "gp") if second == "contribution" else ("date", "amount")
        row = only_keys(entry, keys, "%s[%d]" % (label, i))
        day = day_of(need(row, "date"), label + " date")
        if second == "contribution":
            flows.append(Flow(day, money_amount(need(row, "lp"), label + " lp"), money_amount(need(row, "gp"), label + " gp")))
        else:
            flows.append(Flow(day, money_amount(need(row, "amount"), label + " amount"), ZERO))
    return sorted(flows, key=lambda f: f.day)


def parse_deal(raw: Any, position: int) -> Deal:
    row = only_keys(raw, ("id", "contributions", "distributions"), "deals[%d]" % position)
    name = need(row, "id")
    if not isinstance(name, str) or not 1 <= len(name) <= 40 or any(c not in ID_CHARS for c in name):
        raise InputError("deals[%d] needs an id of 1 to 40 letters, digits, dash, underscore or dot" % position)
    contributions = parse_flows(need(row, "contributions"), "deal %s contributions" % name, "contribution")
    distributions = parse_flows(need(row, "distributions"), "deal %s distributions" % name, "distribution")
    if distributions[0].day < contributions[0].day:
        raise InputError("deal %s has a distribution before its first contribution" % name)
    return Deal(name, contributions, distributions)


def parse_stated(raw: Any, position: int) -> Stated:
    label = "stated[%d]" % position
    row = only_keys(raw, ("deal", "date", "tiers"), label)
    deal = need(row, "deal")
    if not isinstance(deal, str):
        raise InputError("%s.deal must be a string" % label)
    tiers: List[Flow] = []
    day = day_of(need(row, "date"), label + ".date")
    for entry in items(need(row, "tiers"), label + ".tiers", 1, 20):
        part = only_keys(entry, ("lp", "gp"), label + ".tiers entry")
        tiers.append(Flow(day, money_amount(need(part, "lp"), label + " lp", True), money_amount(need(part, "gp"), label + " gp", True)))
    return Stated(deal, day, tiers)


def check_stated(terms: Terms, deals: List[Deal], stated: List[Stated]) -> None:
    seen = set()
    for entry in stated:
        if terms.structure == "european":
            days = [f.day for d in deals for f in d.distributions]
            known = entry.deal == "fund"
        else:
            days = [f.day for d in deals if d.id == entry.deal for f in d.distributions]
            known = any(d.id == entry.deal for d in deals)
        if not known:
            raise InputError("stated entry for unknown deal %s (european uses fund)" % entry.deal)
        if entry.day not in days:
            raise InputError("stated entry %s %s is not on a distribution date" % (entry.deal, entry.day.isoformat()))
        if (entry.deal, entry.day) in seen:
            raise InputError("duplicate stated entry %s %s" % (entry.deal, entry.day.isoformat()))
        seen.add((entry.deal, entry.day))


def parse_document(data: bytes) -> Document:
    try:
        raw = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise InputError("not valid UTF-8 JSON")
    top = only_keys(raw, ("terms", "deals", "stated"), "the document")
    terms = parse_terms(need(top, "terms"))
    deals = [parse_deal(d, i) for i, d in enumerate(items(need(top, "deals"), "deals", 1, MAX_DEALS))]
    if len({d.id for d in deals}) != len(deals):
        raise InputError("duplicate deal id")
    if sum(len(d.contributions) for d in deals) > MAX_FLOWS or sum(len(d.distributions) for d in deals) > MAX_FLOWS:
        raise InputError("a file may hold at most %d contributions and %d distributions in all" % (MAX_FLOWS, MAX_FLOWS))
    stated = [parse_stated(s, i) for i, s in enumerate(items(top.get("stated", []), "stated", 0, MAX_STATED))]
    check_stated(terms, deals, stated)
    return Document(terms, deals, stated)
