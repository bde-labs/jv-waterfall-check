from datetime import date
from decimal import Decimal
from typing import List, NamedTuple

from .calc import money
from .engine import run
from .model import ACCRUALS, DAY_COUNTS, TOLERANCE, ZERO, DayResult, Document, Finding, Flow


class Group(NamedTuple):
    label: str
    contributions: List[Flow]
    distributions: List[Flow]
    results: List[DayResult]


class Evaluation(NamedTuple):
    findings: List[Finding]
    groups: List[Group]


def make_groups(doc: Document) -> List[Group]:
    tiers = doc.terms.tiers
    if doc.terms.structure == "european":
        contributions = [c for d in doc.deals for c in d.contributions]
        distributions = [x for d in doc.deals for x in d.distributions]
        return [Group("fund", contributions, distributions, run(tiers, contributions, distributions))]
    return [Group(d.id, d.contributions, d.distributions, run(tiers, d.contributions, d.distributions)) for d in doc.deals]


def near(left: Decimal, right: Decimal) -> bool:
    return abs(left - right) <= TOLERANCE


def alternatives(doc: Document, group: Group, position: int, day: date, lp: Decimal, gp: Decimal) -> List[str]:
    tier = doc.terms.tiers[position]
    found: List[str] = []
    for accrual in ACCRUALS:
        for day_count in DAY_COUNTS:
            if (accrual, day_count) == (tier.accrual, tier.day_count):
                continue
            swapped = list(doc.terms.tiers[:position]) + [tier._replace(accrual=accrual, day_count=day_count)]
            known = [f for f in group.distributions if f.day <= day]
            row = run(swapped, group.contributions, known)[-1].rows[position]
            if near(row.lp, lp) and near(row.gp, gp):
                found.append("%s/%s" % (accrual, day_count))
    return found


def check_entry(doc: Document, group: Group, result: DayResult, stated: List[Flow], path: str) -> List[Finding]:
    out: List[Finding] = []
    day = result.day.isoformat()

    def add(check: str, severity: str, message: str) -> None:
        out.append(Finding(path, group.label, day, check, severity, message))

    tiers = doc.terms.tiers
    if len(stated) != len(tiers):
        add("conservation", "error", "stated statement has %d tiers but terms.tiers has %d" % (len(stated), len(tiers)))
        return out
    for number, amounts in enumerate(stated, 1):
        if amounts.lp < ZERO or amounts.gp < ZERO:
            add("conservation", "error", "tier %d has a negative amount (lp %s, gp %s)" % (number, money(amounts.lp), money(amounts.gp)))
    total = sum((a.lp + a.gp for a in stated), ZERO)
    if total != result.total:
        add("conservation", "error", "stated tiers add to %s but the distribution is %s (off by %s)" % (money(total), money(result.total), money(total - result.total)))
    for position, (tier, row, amounts) in enumerate(zip(tiers, result.rows, stated)):
        if near(row.lp, amounts.lp) and near(row.gp, amounts.gp):
            continue
        text = "tier %d %s: stated lp %s gp %s, expected lp %s gp %s" % (
            row.index, tier.kind, money(amounts.lp), money(amounts.gp), money(row.lp), money(row.gp))
        if tier.kind == "pref":
            hits = alternatives(doc, group, position, result.day, amounts.lp, amounts.gp)
            hint = "; matches %s, declared %s/%s" % (", ".join(hits), tier.accrual, tier.day_count) if hits else ""
            add("pref-convention", "error", "%s (%s, declared %s/%s)%s" % (text, row.detail, tier.accrual, tier.day_count, hint))
        elif tier.kind == "catch_up":
            add("catch-up", "error", "%s; expected size %s" % (text, row.detail))
        else:
            add("irr-tiers", "error", "%s (%s)" % (text, row.detail))
    prefs = [i for i, t in enumerate(tiers) if t.kind == "pref"]
    if prefs:
        before = sum((r.rows[prefs[0]].lp + r.rows[prefs[0]].gp for r in group.results if r.day < result.day), ZERO)
        returned = before + stated[prefs[0]].lp + stated[prefs[0]].gp
        capital = sum((c.lp + c.gp for c in group.contributions if c.day <= result.day), ZERO)
        later = sum((a.lp + a.gp for a in stated[prefs[0] + 1:]), ZERO)
        if returned < capital and later > ZERO:
            add("pref-convention", "error", "pref or promote paid before return of capital (capital %s, returned %s, later tiers %s)" % (money(capital), money(returned), money(later)))
    return out


def evaluate(doc: Document, path: str) -> Evaluation:
    groups = make_groups(doc)
    findings: List[Finding] = []
    for group in groups:
        for entry in doc.stated:
            if entry.deal != group.label:
                continue
            for result in group.results:
                if result.day == entry.day:
                    findings.extend(check_entry(doc, group, result, entry.tiers, path))
    if doc.terms.structure == "american_naive":
        pooled = make_groups(doc._replace(terms=doc.terms._replace(structure="european")))[0]
        naive = sum((r.gp for g in groups for res in g.results for r in res.rows), ZERO)
        whole = sum((r.gp for res in pooled.results for r in res.rows), ZERO)
        last = max(res.day for g in groups for res in g.results).isoformat()
        message = "GP gets %s deal by deal vs %s whole-fund; a clawback would need %s" % (money(naive), money(whole), money(max(ZERO, naive - whole)))
        findings.append(Finding(path, "fund", last, "structure", "info", message))
    return Evaluation(findings, groups)
