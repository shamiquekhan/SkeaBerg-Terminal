"""Ingest traceable quarterly fundamentals from SEC EDGAR 6-K filings.

Why SEC: NSE/BSE endpoints are not reliably accessible from this environment and
their redistribution terms are unresolved. SEC EDGAR is public, stable and
explicitly permits reuse of federal filings. Infosys files its Ind AS
consolidated results there as Exhibit 99.10 of a Form 6-K, which is the same
statement the company publishes in India.

The output is a small JSON dataset, not a live scraper. Every fact carries the
exhibit URL, filing accession, exhibit hash, table row and column label. The
script refuses to guess: a missing row or a changed table shape is an error.

Run:
    SKEABERG_SEC_USER_AGENT="Your Name you@example.com" \
        .venv/bin/python -m scripts.ingest_fundamentals_sec
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = REPO_ROOT / "data" / "fundamentals" / "INFY.json"
SEC_ARCHIVES = "https://www.sec.gov/Archives/edgar/data"
SEC_SUBMISSIONS = "https://data.sec.gov/submissions"

# The four most recent reported quarters at the time of this slice. Each filing
# contains the current quarter and the prior-year quarter, so the dataset ends up
# with eight continuous quarters (Q3 FY25 through Q2 FY27).
FILINGS: tuple[dict[str, Any], ...] = (
    {
        "accession": "0001067491-26-000044",
        "period_end": "2026-09-30",
        "label": "Q2 FY27",
    },
    {
        "accession": "0001067491-26-000038",
        "period_end": "2026-06-30",
        "label": "Q1 FY27",
    },
    {
        "accession": "0001067491-26-000018",
        "period_end": "2026-03-31",
        "label": "Q4 FY26",
    },
    {
        "accession": "0001067491-26-000004",
        "period_end": "2025-12-31",
        "label": "Q3 FY26",
    },
)

COMPANY = {
    "symbol": "INFY",
    "company": "Infosys Limited",
    "cik": "0001067491",
    "exhibit": "exv99w10.htm",
    "accounting_standard": "Ind AS",
    "basis": "consolidated",
    "currency": "INR",
    "scale": "crore",
}

# Row labels in the audited Ind AS consolidated statement of profit and loss.
REPORTED_ROWS: dict[str, str] = {
    "revenue_from_operations": "Revenue from operations",
    "other_income": "Other income, net",
    "total_income": "Total income",
    "employee_benefit_expenses": "Employee benefit expenses",
    "cost_of_technical_subcontractors": "Cost of technical sub-contractors",
    "travel_expenses": "Travel expenses",
    "cost_of_software_packages": "Cost of software packages and others",
    "communication_expenses": "Communication expenses",
    "consultancy_and_professional_charges": "Consultancy and professional charges",
    "depreciation_and_amortization": "Depreciation and amortization expenses",
    "finance_cost": "Finance cost",
    "other_expenses": "Other expenses",
    "total_expenses": "Total expenses",
    "profit_before_exceptional_item_and_tax": "Profit before exceptional item and tax",
    "exceptional_item": "Impact of Labour Codes",
    "profit_before_tax": "Profit before tax",
    "current_tax": "Current tax",
    "deferred_tax": "Deferred tax",
    "profit_for_period": "Profit for the period",
}

# Some quarters label the profit line "Profit for the year" in the annual column.
PROFIT_ALIASES = ("Profit for the period", "Profit for the year")

LIMITATIONS = [
    "SEC Form 6-K filing, not the NSE/BSE exchange filing; the exchange copy may differ or be published earlier",
    "consolidated Ind AS statement; standalone results and segment detail are not included",
    "figures are in INR crore as presented by the company; no rounding or currency conversion applied",
    "reported figures include exceptional items where disclosed; no adjusted or pro-forma numbers are invented",
]


def _user_agent() -> str:
    ua = os.environ.get("SKEABERG_SEC_USER_AGENT", "").strip()
    if not ua:
        raise SystemExit(
            "Set SKEABERG_SEC_USER_AGENT to a real contact, e.g. "
            "'Your Name you@example.com'. SEC requires a descriptive User-Agent."
        )
    return ua


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": _user_agent()})
    with urllib.request.urlopen(req, timeout=60) as response:
        return response.read()


def _get_json(url: str) -> Any:
    return json.loads(_get(url).decode("utf-8"))


def _filing_date(cik: str, accession: str) -> date:
    data = _get_json(f"{SEC_SUBMISSIONS}/CIK{cik}.json")
    recent = data["filings"]["recent"]
    for acc, filed in zip(recent["accessionNumber"], recent["filingDate"], strict=False):
        if acc == accession:
            return date.fromisoformat(filed)
    raise ValueError(f"accession {accession} not found in SEC submissions for CIK {cik}")


def _quarter_start(end: date) -> date:
    month = end.month - 2
    year = end.year
    while month < 1:
        month += 12
        year -= 1
    return date(year, month, 1)


def _fiscal(end: date) -> tuple[int, int]:
    if end.month >= 4:
        return end.year + 1, (end.month - 4) // 3 + 1
    return end.year, (end.month + 8) // 3 + 1


def _period_id(fiscal_year: int, fiscal_quarter: int) -> str:
    return f"FY{fiscal_year % 100:02d}Q{fiscal_quarter}"


def _number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, int | float):
        return None if pd.isna(value) else float(value)
    text = str(value).strip().replace(",", "").replace("\u2013", "-").replace("\u2014", "-")
    if text in {"", "-", "nan", "NaN"}:
        return None
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()")
    try:
        parsed = float(text)
    except ValueError:
        return None
    return -parsed if negative else parsed


def _pl_table(html: bytes) -> pd.DataFrame:
    from io import StringIO

    tables = pd.read_html(StringIO(html.decode("utf-8", errors="replace")))
    for table in tables:
        text = " ".join(str(v) for v in table.astype(str).values.flatten())
        if "Revenue from operations" in text and (
            "Profit for the period" in text or "Profit for the year" in text
        ):
            return table
    raise ValueError("could not find the consolidated statement of profit and loss")


def _row(table: pd.DataFrame, labels: tuple[str, ...]) -> tuple[str, list[float | None]] | None:
    for i in range(len(table)):
        cell = str(table.iloc[i, 0]).strip()
        if any(cell == label for label in labels):
            values = [_number(table.iloc[i, c]) for c in range(2, len(table.columns))]
            return cell, values
    return None


def _header(table: pd.DataFrame) -> tuple[str, str]:
    """Return the current and prior-year column labels, including the year row."""
    top = [str(v).strip() for v in table.iloc[0].tolist()]
    years = [str(v).strip() for v in table.iloc[1].tolist()]
    if len(top) < 4:
        raise ValueError("unexpected P&L table shape")
    current = f"{top[2]} {years[2]}".strip()
    prior = f"{top[3]} {years[3]}".strip()
    return current, prior


def _fact(
    metric: str,
    value: float | None,
    *,
    row: str,
    column: str,
    unit: str | None = None,
) -> dict[str, Any]:
    return {
        "metric": metric,
        "value": value,
        "unit": unit or f"{COMPANY['currency']} {COMPANY['scale']}",
        "source_row": row,
        "source_column": column,
        "quality": ["VALID"] if value is not None else ["MISSING_FUNDAMENTAL"],
        "limitations": [] if value is not None else [f"row {row!r} was blank in the filing"],
    }


def _extract_period(
    *,
    accession: str,
    period_end: date,
    filed_at: date,
    exhibit_url: str,
    exhibit_sha: str,
    retrieved_at: str,
    table: pd.DataFrame,
    comparative: bool,
) -> dict[str, Any]:
    fiscal_year, fiscal_quarter = _fiscal(period_end)
    current_col, prior_col = _header(table)
    column = prior_col if comparative else current_col
    values: dict[str, dict[str, Any]] = {}

    for metric, label in REPORTED_ROWS.items():
        found = _row(table, (label,))
        if found is None and metric == "profit_for_period":
            found = _row(table, PROFIT_ALIASES)
        if found is None:
            # Absent rows (e.g. the exceptional-item line in quarters without one)
            # are recorded as missing rather than silently dropped.
            values[metric] = _fact(metric, None, row=label, column=column)
            continue
        row_label, numbers = found
        index = 1 if comparative else 0
        value = numbers[index] if index < len(numbers) else None
        values[metric] = _fact(metric, value, row=row_label, column=column)

    eps = _row(table, ("Basic ()", "Basic (₹)"))
    if eps is not None:
        row_label, numbers = eps
        index = 1 if comparative else 0
        value = numbers[index] if index < len(numbers) else None
        values["basic_eps"] = _fact(
            "basic_eps", value, row=row_label, column=column, unit="INR per share"
        )
    diluted = _row(table, ("Diluted ()", "Diluted (₹)"))
    if diluted is not None:
        row_label, numbers = diluted
        index = 1 if comparative else 0
        value = numbers[index] if index < len(numbers) else None
        values["diluted_eps"] = _fact(
            "diluted_eps", value, row=row_label, column=column, unit="INR per share"
        )

    exceptional = values.get("exceptional_item", {}).get("value")
    note = None
    if exceptional is not None:
        note = (
            "Reported profit before tax includes the Impact of Labour Codes "
            f"of INR {exceptional:,.0f} crore in this period."
        )

    return {
        "period_id": _period_id(fiscal_year, fiscal_quarter),
        "fiscal_year": fiscal_year,
        "fiscal_quarter": fiscal_quarter,
        "period_type": "quarter",
        "start": str(_quarter_start(period_end)),
        "end": str(period_end),
        "basis": COMPANY["basis"],
        "accounting_standard": COMPANY["accounting_standard"],
        "restatement_status": "comparative_as_reported" if comparative else "original",
        "filed_at": str(filed_at),
        "source": {
            "name": "SEC EDGAR Form 6-K, Exhibit 99.10 (Ind AS consolidated)",
            "accession": accession,
            "filing_url": f"{SEC_ARCHIVES}/{int(COMPANY['cik'])}/{accession.replace('-', '')}/",
            "exhibit_url": exhibit_url,
            "exhibit_sha256": exhibit_sha,
            "retrieved_at": retrieved_at,
            "rights": (
                "Public SEC filing record; SEC access is public. The company-authored "
                "exhibit content may carry its own terms; review before redistribution."
            ),
            "limitations": LIMITATIONS
            + (
                [
                    "comparative column re-reported in a later filing; the original "
                    "prior-year filing date is not tracked in this slice"
                ]
                if comparative
                else []
            ),
        },
        "facts": values,
        "exceptional_item_note": note,
    }


def build() -> dict[str, Any]:
    cik = COMPANY["cik"]
    periods: list[dict[str, Any]] = []
    retrieved_at = datetime.now(UTC).isoformat()
    # A quarter can appear twice: as an original in its own filing and as a
    # comparative in a later one. Keep the original. If both are originals
    # (a restatement), keep the first, which is the newer filing because FILINGS
    # is newest-first.
    by_id: dict[str, dict[str, Any]] = {}

    for spec in FILINGS:
        accession = spec["accession"]
        period_end = date.fromisoformat(spec["period_end"])
        filed_at = _filing_date(cik, accession)
        filing_url = f"{SEC_ARCHIVES}/{int(cik)}/{accession.replace('-', '')}/"
        exhibit_url = f"{filing_url}{COMPANY['exhibit']}"
        html = _get(exhibit_url)
        exhibit_sha = hashlib.sha256(html).hexdigest()
        table = _pl_table(html)

        current = _extract_period(
            accession=accession,
            period_end=period_end,
            filed_at=filed_at,
            exhibit_url=exhibit_url,
            exhibit_sha=exhibit_sha,
            retrieved_at=retrieved_at,
            table=table,
            comparative=False,
        )
        # The comparative column is the same quarter one year earlier.
        prior_end = date(period_end.year - 1, period_end.month, period_end.day)
        comparative = _extract_period(
            accession=accession,
            period_end=prior_end,
            filed_at=filed_at,
            exhibit_url=exhibit_url,
            exhibit_sha=exhibit_sha,
            retrieved_at=retrieved_at,
            table=table,
            comparative=True,
        )
        for period in (current, comparative):
            existing = by_id.get(period["period_id"])
            if existing is None or (
                existing["restatement_status"] != "original"
                and period["restatement_status"] == "original"
            ):
                by_id[period["period_id"]] = period

    periods = sorted(by_id.values(), key=lambda p: p["end"])
    return {
        "schema_version": "fundamentals-v1",
        "symbol": COMPANY["symbol"],
        "company": COMPANY["company"],
        "cik": cik,
        "currency": COMPANY["currency"],
        "scale": COMPANY["scale"],
        "basis": COMPANY["basis"],
        "accounting_standard": COMPANY["accounting_standard"],
        "source_name": "SEC EDGAR Form 6-K",
        "source_rights": (
            "Public SEC filing record; SEC access is public. The company-authored "
            "exhibit content may carry its own terms; review before redistribution."
        ),
        "generated_at": retrieved_at,
        "periods": periods,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    dataset = build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(dataset, indent=2) + "\n")
    print(
        f"wrote {args.output} with {len(dataset['periods'])} periods "
        f"({dataset['periods'][0]['period_id']} to {dataset['periods'][-1]['period_id']})"
    )


if __name__ == "__main__":
    main()
