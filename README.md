# jv-waterfall-check

Recheck a joint-venture distribution waterfall tier by tier, to the cent.

[![Checks](https://github.com/bde-labs/jv-waterfall-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/jv-waterfall-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a file on your machine.
uvx --from git+https://github.com/bde-labs/jv-waterfall-check jv-waterfall-check path/to/statement.json

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/jv-waterfall-check
jv-waterfall-check path/to/statement.json

# Or clone the repository and run the module
git clone https://github.com/bde-labs/jv-waterfall-check.git && cd jv-waterfall-check
python3 -B -m jv_waterfall_check samples/valid.json
```

A clean run of `samples/valid.json` ends with:

```
samples/valid.json:fund:2029-01-01 tier 1 pref: lp=1,259,712.00 gp=0.00
samples/valid.json:fund:2029-01-01 tier 2 catch_up: lp=0.00 gp=64,928.00
samples/valid.json:fund:2029-01-01 tier 3 split: lp=140,288.00 gp=35,072.00
files: 1, distributions: 1, errors: 0, warnings: 0
```

An offline engineering demo that rechecks a made-up real estate joint venture or fund distribution statement tier by tier: that every dollar is allocated to the cent, the preferred return under the convention the deal declares, the GP catch-up, IRR-hurdle promote tiers, and how much more the GP would get deal by deal than whole-fund. It reads JSON files and writes nothing.

**This is a demo on made-up cash flows. It is not investment, legal, tax or accounting advice. It is not a fund-administration system.** Real agreements vary; the accrual and day count are declared inputs, not assumptions about any agreement. `american_naive` is not ILPA's deal-by-deal tier 1. There is no clawback, escrow, fee or tax-distribution logic.

## Run it

```
python3 -B -m jv_waterfall_check [--json] FILE...
bash check
```

Each file is UTF-8 JSON, at most 200,000 bytes: `{"terms": {...}, "deals": [...], "stated": [...]}`. At most 20 deals and 60 contributions and 60 distributions in all. Amounts are decimal strings and use `decimal.Decimal` with 50 digits; dates are ISO dates. Output is one line per finding, `<file>:<deal>:<date> <check-id> <severity>: <message>`, then one line per tier of every distribution, then a totals line. Exit 1 if any `error`, else 0; exit 2 with one `error:` line on stderr for invalid input.

## Terms

- `structure`: `european` pools every deal's flows into one run called `fund`; `american_naive` runs each deal on its own flows and prints the pooled comparison.
- `tiers`, in order, ending with one `split` tier: `pref` (`rate`, `accrual`, `day_count`; at most one), `catch_up` (`gp_share`, `carry`; at most one; `gp_share` must exceed `carry`), `irr_split` (`rate`, `lp_pct`) and `split` (`lp_pct`).
- Growth factor at rate r over tau = days/365 (`act365`) or US 30/360 days/360: `simple` 1 + r x tau; `compound_exponent` (1 + r)^tau; `compound_anniversary` (1 + r)^k x (1 + r x f) with k full years and f the rest; `compound_quarterly` (1 + r/4)^(4 tau); `compound_daily` (1 + r/365)^days.
- A member's need at a date is its contributions grown to that date minus its earlier pref receipts grown to that date, never below 0. The pref tier is the members' total need, shared in proportion to each member's need. An `irr_split` tier is the LP's need at the tier rate (actual/365, annual compounding, all earlier LP receipts of any tier) divided by `lp_pct`.
- The catch-up is (carry x P - G) / (gp_share - carry), with P the cash paid so far less the capital returned and G the promote the GP has already received, capped by the cash left.
- Each tier total rounds half-up to the cent; the GP part is the unrounded tier times the GP fraction, rounded half-up; the LP gets the rest; the last tier takes what is left.

## What it checks

- **conservation**: the stated tiers add to the distribution to the cent, none is negative, and there are as many as `terms.tiers`.
- **pref-convention**: the stated pref tier matches the declared accrual and day count within $0.01; when it matches another pair, the message names it. Cash in a later tier while capital is unreturned is an `error`.
- **catch-up**: the stated catch-up tier matches; the message prints P and the formula.
- **irr-tiers**: stated `irr_split` and `split` tiers match.
- **structure**: for `american_naive`, an `info` line: "GP gets X deal by deal vs Y whole-fund; a clawback would need Z".

Omitted `stated` entries are computed and printed, not compared. Out of scope: ILPA deal-by-deal tier 1, clawbacks, fees, GP commitment carve-outs, multiple investor classes and multiple-of-capital hurdles. ILPA documents are cited, not bundled: https://ilpa.org/wp-content/uploads/2020/07/ILPA-Model-LPA-Term-Sheet-DBD-Version.pdf .

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/jv-waterfall-check/issues) or start a [discussion](https://github.com/bde-labs/jv-waterfall-check/discussions). Run `bash check` from the repository root to verify all tests offline.
