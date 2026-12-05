import io
import json
import os
import unittest
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from jv_waterfall_check.calc import anniversary, days360, money
from jv_waterfall_check.checks import evaluate
from jv_waterfall_check.cli import main
from jv_waterfall_check.load import parse_document
from jv_waterfall_check.model import DayResult, Finding

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "samples")
LP = [{"date": "2026-01-01", "lp": "1000000.00", "gp": "0.00"}]


def pref(accrual: str = "compound_anniversary", day_count: str = "act365") -> Dict[str, Any]:
    return {"type": "pref", "rate": "0.08", "accrual": accrual, "day_count": day_count}


def catch(share: str = "1.0", carry: str = "0.20") -> Dict[str, Any]:
    return {"type": "catch_up", "gp_share": share, "carry": carry}


def split(pct: str = "0.80") -> Dict[str, Any]:
    return {"type": "split", "lp_pct": pct}


def irr(rate: str, pct: str) -> Dict[str, Any]:
    return {"type": "irr_split", "rate": rate, "lp_pct": pct}


def dists(*pairs: Tuple[str, str]) -> List[Dict[str, str]]:
    return [{"date": day, "amount": amount} for day, amount in pairs]


def tier(lp: str, gp: str) -> Dict[str, str]:
    return {"lp": lp, "gp": gp}


def payload(tiers: List[Dict[str, Any]], contributions: Optional[List[Dict[str, str]]] = None, distributions: Optional[List[Dict[str, str]]] = None,
            stated: Optional[List[Dict[str, Any]]] = None, structure: str = "european", deals: Optional[List[Dict[str, Any]]] = None) -> bytes:
    items = deals if deals is not None else [{"id": "D-1", "contributions": contributions or LP, "distributions": distributions or dists(("2029-01-01", "1500000.00"))}]
    return json.dumps({"terms": {"structure": structure, "tiers": tiers}, "deals": items, "stated": stated or []}).encode("utf-8")


def days_of(data: bytes) -> List[DayResult]:
    return evaluate(parse_document(data), "t.json").groups[0].results


def amounts(day: DayResult) -> List[Tuple[str, str]]:
    return [(money(r.lp), money(r.gp)) for r in day.rows]


def findings(data: bytes, check: str = "", severity: str = "error") -> List[Finding]:
    found = evaluate(parse_document(data), "t.json").findings
    return [f for f in found if f.severity == severity and (not check or f.check == check)]


def pref_only(accrual: str, day_count: str, day: str = "2029-01-01") -> str:
    data = payload([pref(accrual, day_count), split()], distributions=dists((day, "2000000.00")))
    return money(days_of(data)[0].rows[0].lp - Decimal("1000000"))


def run(data: bytes, *flags: str) -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(list(flags) + ["t.json"], out, err, lambda path: data)
    return code, out.getvalue(), err.getvalue()


def sample(name: str) -> bytes:
    with open(os.path.join(SAMPLES, name), "rb") as handle:
        return handle.read()


class PrefConventionTests(unittest.TestCase):
    def test_simple_30_360(self) -> None:
        self.assertEqual(pref_only("simple", "30_360"), "240,000.00")

    def test_simple_act365(self) -> None:
        self.assertEqual(pref_only("simple", "act365"), "240,219.18")

    def test_compound_anniversary(self) -> None:
        self.assertEqual(pref_only("compound_anniversary", "act365"), "259,712.00")

    def test_compound_exponent(self) -> None:
        self.assertEqual(pref_only("compound_exponent", "act365"), "259,977.64")

    def test_compound_quarterly(self) -> None:
        self.assertEqual(pref_only("compound_quarterly", "act365"), "268,517.05")

    def test_compound_daily(self) -> None:
        self.assertEqual(pref_only("compound_daily", "act365"), "271,494.34")

    def test_exponent_30_360_is_whole_years(self) -> None:
        self.assertEqual(pref_only("compound_exponent", "30_360"), "259,712.00")

    def test_anniversary_with_partial_year(self) -> None:
        self.assertEqual(pref_only("compound_anniversary", "act365", "2029-07-02"), "309,962.43")

    def test_stated_other_convention_is_named(self) -> None:
        stated = [{"deal": "fund", "date": "2029-01-01", "tiers": [tier("1259977.64", "0.00"), tier("0.00", "64928.00"), tier("140022.36", "35072.00")]}]
        found = findings(payload([pref(), catch(), split()], stated=stated), "pref-convention")
        self.assertEqual(len(found), 1)
        self.assertIn("matches compound_exponent/act365, declared compound_anniversary/act365", found[0].message)

    def test_stated_unknown_convention_has_no_hint(self) -> None:
        stated = [{"deal": "fund", "date": "2029-01-01", "tiers": [tier("1250000.00", "0.00"), tier("0.00", "64928.00"), tier("185072.00", "0.00")]}]
        found = findings(payload([pref(), catch(), split()], stated=stated), "pref-convention")
        self.assertEqual(len(found), 1)
        self.assertNotIn("matches", found[0].message)

    def test_pref_pro_rata_to_needs(self) -> None:
        contributions = [{"date": "2026-01-01", "lp": "800000.00", "gp": "200000.00"}]
        day = days_of(payload([pref(), split()], contributions, dists(("2029-01-01", "600000.00"))))[0]
        self.assertEqual(amounts(day)[0], ("480,000.00", "120,000.00"))

    def test_later_contribution_and_earlier_distribution(self) -> None:
        contributions = LP + [{"date": "2027-01-01", "lp": "500000.00", "gp": "0.00"}]
        days = days_of(payload([pref("compound_exponent"), split()], contributions, dists(("2027-07-01", "100000.00"), ("2029-01-01", "5000000.00"))))
        self.assertEqual(amounts(days[0])[0], ("100,000.00", "0.00"))
        self.assertEqual(money(days[1].rows[0].lp), "1,731,004.55")


class CatchUpTests(unittest.TestCase):
    def test_full_catch_up(self) -> None:
        day = days_of(payload([pref(), catch(), split()]))[0]
        self.assertEqual(amounts(day), [("1,259,712.00", "0.00"), ("0.00", "64,928.00"), ("140,288.00", "35,072.00")])
        self.assertEqual(money(day.rows[1].gp + day.rows[2].gp), "100,000.00")

    def test_half_catch_up(self) -> None:
        day = days_of(payload([pref(), catch("0.5"), split()]))[0]
        self.assertEqual(amounts(day), [("1,259,712.00", "0.00"), ("86,570.66", "86,570.67"), ("53,717.34", "13,429.33")])
        self.assertEqual((money(day.rows[0].lp + day.rows[1].lp + day.rows[2].lp), money(day.rows[1].gp + day.rows[2].gp)), ("1,400,000.00", "100,000.00"))

    def test_catch_up_capped_by_remaining_cash(self) -> None:
        day = days_of(payload([pref(), catch(), split()], distributions=dists(("2029-01-01", "1300000.00"))))[0]
        self.assertEqual(amounts(day), [("1,259,712.00", "0.00"), ("0.00", "40,288.00"), ("0.00", "0.00")])

    def test_catch_up_across_two_distributions(self) -> None:
        days = days_of(payload([pref(), catch(), split()], distributions=dists(("2028-01-01", "1250000.00"), ("2029-01-01", "1000000.00"))))
        gp = sum((r.gp for d in days for r in d.rows), Decimal(0))
        self.assertLess(abs(gp - Decimal("0.2") * (Decimal("2250000.00") - Decimal("1000000.00"))), Decimal("0.02"))

    def test_wrong_catch_up_prints_formula(self) -> None:
        stated = [{"deal": "fund", "date": "2029-01-01", "tiers": [tier("1259712.00", "0.00"), tier("0.00", "50000.00"), tier("152230.40", "38057.60")]}]
        found = findings(payload([pref(), catch(), split()], stated=stated), "catch-up")
        self.assertEqual(len(found), 1)
        self.assertIn("(0.2 x P - G) / (1 - 0.2) = 64,928.00 with P = 259,712.00 and G = 0.00", found[0].message)

    def test_same_day_distributions_merge(self) -> None:
        data = payload([pref(), catch(), split()], distributions=dists(("2029-01-01", "1000000.00"), ("2029-01-01", "500000.00")))
        self.assertEqual(amounts(days_of(data)[0])[1], ("0.00", "64,928.00"))


class IrrTierTests(unittest.TestCase):
    TIERS = [irr("0.08", "0.90"), irr("0.12", "0.72"), split("0.54")]
    CONTRIBUTIONS = [{"date": "2026-01-01", "lp": "900000.00", "gp": "100000.00"}]
    DISTRIBUTIONS = dists(("2027-01-01", "100000.00"), ("2029-01-01", "1700000.00"))

    def days(self) -> List[DayResult]:
        return days_of(payload(self.TIERS, self.CONTRIBUTIONS, self.DISTRIBUTIONS))

    def test_first_distribution_all_in_tier_one(self) -> None:
        self.assertEqual(amounts(self.days()[0]), [("90,000.00", "10,000.00"), ("0.00", "0.00"), ("0.00", "0.00")])

    def test_second_distribution_sizes_each_tier(self) -> None:
        self.assertEqual(amounts(self.days()[1]), [("1,028,981.74", "114,331.30"), ("122,915.06", "47,800.30"), ("208,424.66", "177,546.94")])

    def test_wrong_irr_tier_is_error(self) -> None:
        stated = [{"deal": "fund", "date": "2029-01-01", "tiers": [tier("1028981.74", "114331.30"), tier("120000.00", "50715.36"), tier("208424.66", "177546.94")]}]
        found = findings(payload(self.TIERS, self.CONTRIBUTIONS, self.DISTRIBUTIONS, stated), "irr-tiers")
        self.assertEqual(len(found), 1)
        self.assertIn("tier 2 irr_split", found[0].message)


class StructureTests(unittest.TestCase):
    DEALS = [{"id": "D-1", "contributions": [{"date": "2026-01-01", "lp": "500000.00", "gp": "0.00"}], "distributions": dists(("2028-01-01", "900000.00"))},
             {"id": "D-2", "contributions": [{"date": "2026-01-01", "lp": "500000.00", "gp": "0.00"}], "distributions": dists(("2028-01-01", "300000.00"))}]

    def gp(self, structure: str) -> str:
        data = payload([pref(), catch(), split()], structure=structure, deals=self.DEALS)
        groups = evaluate(parse_document(data), "t.json").groups
        return money(sum((r.gp for g in groups for d in g.results for r in d.rows), Decimal(0)))

    def test_european_pools_the_deals(self) -> None:
        self.assertEqual(self.gp("european"), "33,600.00")

    def test_naive_runs_each_deal(self) -> None:
        self.assertEqual(self.gp("american_naive"), "80,000.00")

    def test_naive_prints_the_gap(self) -> None:
        data = payload([pref(), catch(), split()], structure="american_naive", deals=self.DEALS)
        found = findings(data, "structure", "info")
        self.assertEqual(len(found), 1)
        self.assertIn("GP gets 80,000.00 deal by deal vs 33,600.00 whole-fund; a clawback would need 46,400.00", found[0].message)


class ConservationTests(unittest.TestCase):
    def stated(self, rows: List[Dict[str, str]]) -> bytes:
        return payload([pref(), catch(), split()], stated=[{"deal": "fund", "date": "2029-01-01", "tiers": rows}])

    def test_exact_statement_is_clean(self) -> None:
        data = self.stated([tier("1259712.00", "0.00"), tier("0.00", "64928.00"), tier("140288.00", "35072.00")])
        self.assertEqual(findings(data), [])

    def test_one_cent_over_is_error(self) -> None:
        found = findings(self.stated([tier("1259712.00", "0.00"), tier("0.00", "64928.00"), tier("140288.01", "35072.00")]), "conservation")
        self.assertEqual(len(found), 1)
        self.assertIn("off by 0.01", found[0].message)

    def test_negative_tier_is_error(self) -> None:
        found = findings(self.stated([tier("1259712.00", "0.00"), tier("-0.01", "64928.01"), tier("140288.00", "35072.00")]), "conservation")
        self.assertEqual(len(found), 1)
        self.assertIn("negative amount", found[0].message)

    def test_wrong_tier_count_is_error(self) -> None:
        found = findings(self.stated([tier("1259712.00", "0.00"), tier("240288.00", "0.00")]), "conservation")
        self.assertEqual(len(found), 1)
        self.assertIn("2 tiers but terms.tiers has 3", found[0].message)

    def test_pref_paid_before_return_of_capital(self) -> None:
        data = payload([pref(), catch(), split()], distributions=dists(("2029-01-01", "800000.00")),
                       stated=[{"deal": "fund", "date": "2029-01-01", "tiers": [tier("700000.00", "0.00"), tier("0.00", "0.00"), tier("80000.00", "20000.00")]}])
        found = findings(data, "pref-convention")
        self.assertEqual(len([f for f in found if "pref or promote paid before return of capital" in f.message]), 1)

    def test_totals_must_be_exact(self) -> None:
        data = self.stated([tier("1259712.00", "0.00"), tier("0.00", "64928.00"), tier("140287.99", "35072.00")])
        self.assertEqual(len(findings(data, "conservation")), 1)


class HelperTests(unittest.TestCase):
    def test_days360_us_rule(self) -> None:
        self.assertEqual([days360(date(2026, 1, 31), date(2026, 3, 31)), days360(date(2026, 1, 29), date(2026, 3, 31)), days360(date(2026, 1, 1), date(2029, 1, 1))], [60, 62, 1080])

    def test_days360_us_february_month_end(self) -> None:
        self.assertEqual(days360(date(2026, 2, 28), date(2026, 3, 31)), 30)
        self.assertEqual(days360(date(2024, 2, 29), date(2024, 3, 31)), 30)
        self.assertEqual(days360(date(2024, 2, 28), date(2024, 3, 31)), 33)
        self.assertEqual(days360(date(2024, 2, 29), date(2025, 2, 28)), 360)
        self.assertEqual(days360(date(2026, 1, 31), date(2026, 2, 28)), 28)
        self.assertEqual(days360(date(2026, 2, 28), date(2026, 3, 1)), 1)
        data = payload(
            [pref("simple", "30_360"), split()],
            [{"date": "2026-02-28", "lp": "100000.00", "gp": "0.00"}],
            dists(("2026-03-31", "105000.00")),
        )
        self.assertEqual(money(days_of(data)[0].rows[0].lp - Decimal("100000.00")), "666.67")

    def test_anniversary_of_leap_day(self) -> None:
        self.assertEqual((anniversary(date(2028, 2, 29), 1), anniversary(date(2028, 2, 29), 4)), (date(2029, 2, 28), date(2032, 2, 29)))


class InputTests(unittest.TestCase):
    def bad(self, data: bytes) -> str:
        code, out, err = run(data)
        self.assertEqual((code, out), (2, ""))
        return err

    def doc(self) -> Dict[str, Any]:
        return json.loads(payload([pref(), catch(), split()]).decode("utf-8"))

    def test_invalid_json(self) -> None:
        self.assertIn("t.json", self.bad(b"{not json"))

    def test_missing_terms(self) -> None:
        raw = self.doc()
        del raw["terms"]
        self.assertIn("terms", self.bad(json.dumps(raw).encode("utf-8")))

    def test_unknown_accrual(self) -> None:
        self.assertIn("accrual", self.bad(payload([pref("weekly"), split()])))

    def test_negative_contribution(self) -> None:
        self.assertIn("lp", self.bad(payload([pref(), split()], [{"date": "2026-01-01", "lp": "-5.00", "gp": "0.00"}])))

    def test_negative_distribution(self) -> None:
        self.assertIn("amount", self.bad(payload([pref(), split()], distributions=dists(("2029-01-01", "-5.00")))))

    def test_fractional_cent_amounts_rejected(self) -> None:
        self.assertIn("whole cents", self.bad(payload([pref(), split()], [{"date": "2026-01-01", "lp": "1.00", "gp": "0.00"}], dists(("2026-01-01", "0.005")))))
        self.assertIn("whole cents", self.bad(payload([pref(), split()], [{"date": "2026-01-01", "lp": "1.005", "gp": "0.00"}], dists(("2026-01-01", "1.00")))))
        stated = [{"deal": "fund", "date": "2029-01-01", "tiers": [tier("1500000.005", "0.00")]}]
        self.assertIn("whole cents", self.bad(payload([split()], stated=stated)))

    def test_split_not_last(self) -> None:
        self.assertIn("split tier must be the last", self.bad(payload([split(), pref()])))

    def test_missing_split(self) -> None:
        self.assertIn("last tier must be a split", self.bad(payload([pref(), catch()])))

    def test_catch_up_cannot_complete(self) -> None:
        self.assertIn("catch-up cannot complete", self.bad(payload([pref(), catch("0.2", "0.2"), split()])))

    def test_distribution_before_contribution(self) -> None:
        self.assertIn("before its first contribution", self.bad(payload([pref(), split()], distributions=dists(("2025-01-01", "10.00")))))

    def test_stated_unknown_deal(self) -> None:
        stated = [{"deal": "D-1", "date": "2029-01-01", "tiers": [tier("1.00", "0.00")]}]
        self.assertIn("unknown deal", self.bad(payload([split()], stated=stated)))

    def test_stated_date_without_distribution(self) -> None:
        stated = [{"deal": "fund", "date": "2029-02-01", "tiers": [tier("1.00", "0.00")]}]
        self.assertIn("not on a distribution date", self.bad(payload([split()], stated=stated)))

    def test_no_files_is_usage_error(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main([], out, err), 2)
        self.assertIn("FILE", err.getvalue())


class SampleTests(unittest.TestCase):
    def test_valid_samples_exit_0(self) -> None:
        for name in ("valid.json", "valid_irr.json", "valid_naive.json"):
            code, out, err = run(sample(name))
            self.assertEqual((code, err), (0, ""), name)
            self.assertIn("errors: 0", out)

    def test_valid_naive_prints_the_gap(self) -> None:
        self.assertIn("a clawback would need 46,400.00", run(sample("valid_naive.json"))[1])

    def test_fail_sample_exits_1(self) -> None:
        code, out, err = run(sample("fail.json"))
        self.assertEqual((code, err), (1, ""))
        self.assertIn("errors: 10", out)
        for check_id in ("pref-convention error", "catch-up error", "conservation error", "irr-tiers error"):
            self.assertIn(check_id, out)

    def test_fail_irr_sample_exits_1(self) -> None:
        code, out, err = run(sample("fail_irr.json"))
        self.assertEqual((code, err), (1, ""))
        self.assertIn("irr-tiers error", out)

    def test_json_output(self) -> None:
        code, out, err = run(sample("fail.json"), "--json")
        data = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(sorted(data), ["findings", "summary", "tiers"])
        self.assertEqual(len(data["tiers"]), 18)


if __name__ == "__main__":
    unittest.main()
