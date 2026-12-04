"""Deterministic fundamentals metrics.

Reported values are copied from the filing. Derived values are computed here,
once, with the formula and inputs recorded next to the result. No LLM and no UI
code is allowed to do financial arithmetic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from backend.fundamentals.models import FundamentalPeriod

MetricKind = Literal["reported", "derived"]

# Bump when a formula or input definition changes. Evidence ids include this so
# a formula change cannot silently reuse an old citation for a new number.
REGISTRY_VERSION = "fundamentals-metrics-v1"


@dataclass(frozen=True)
class MetricDefinition:
    key: str
    label: str
    unit: str
    kind: MetricKind
    description: str
    formula: str | None = None


METRICS: dict[str, MetricDefinition] = {
    "revenue_from_operations": MetricDefinition(
        "revenue_from_operations",
        "Revenue from operations",
        "INR crore",
        "reported",
        "Revenue from the consolidated statement of profit and loss.",
    ),
    "total_income": MetricDefinition(
        "total_income",
        "Total income",
        "INR crore",
        "reported",
        "Revenue from operations plus other income.",
    ),
    "total_expenses": MetricDefinition(
        "total_expenses",
        "Total expenses",
        "INR crore",
        "reported",
        "Total expenses as reported, including depreciation and finance cost.",
    ),
    "depreciation_and_amortization": MetricDefinition(
        "depreciation_and_amortization",
        "Depreciation and amortisation",
        "INR crore",
        "reported",
        "Depreciation and amortisation expense.",
    ),
    "finance_cost": MetricDefinition(
        "finance_cost",
        "Finance cost",
        "INR crore",
        "reported",
        "Finance cost as reported.",
    ),
    "profit_before_exceptional_item_and_tax": MetricDefinition(
        "profit_before_exceptional_item_and_tax",
        "Profit before exceptional item and tax",
        "INR crore",
        "reported",
        "Reported only in periods that disclose an exceptional item.",
    ),
    "exceptional_item": MetricDefinition(
        "exceptional_item",
        "Exceptional item",
        "INR crore",
        "reported",
        "Exceptional item as reported. In this dataset it is the Impact of Labour Codes.",
    ),
    "profit_before_tax": MetricDefinition(
        "profit_before_tax",
        "Profit before tax",
        "INR crore",
        "reported",
        "Reported profit before tax, after exceptional items where present.",
    ),
    "profit_for_period": MetricDefinition(
        "profit_for_period",
        "Profit for the period",
        "INR crore",
        "reported",
        "Reported profit for the period attributable to the group.",
    ),
    "current_tax": MetricDefinition(
        "current_tax",
        "Current tax",
        "INR crore",
        "reported",
        "Current tax expense as reported.",
    ),
    "deferred_tax": MetricDefinition(
        "deferred_tax",
        "Deferred tax",
        "INR crore",
        "reported",
        "Deferred tax expense as reported.",
    ),
    "basic_eps": MetricDefinition(
        "basic_eps",
        "Basic EPS",
        "INR per share",
        "reported",
        "Basic earnings per equity share as reported.",
    ),
    "diluted_eps": MetricDefinition(
        "diluted_eps",
        "Diluted EPS",
        "INR per share",
        "reported",
        "Diluted earnings per equity share as reported.",
    ),
    "ebitda": MetricDefinition(
        "ebitda",
        "EBITDA",
        "INR crore",
        "derived",
        "Operating EBITDA before other income, depreciation and finance cost.",
        "revenue_from_operations - (total_expenses - depreciation_and_amortization - finance_cost)",
    ),
    "ebitda_margin": MetricDefinition(
        "ebitda_margin",
        "EBITDA margin",
        "ratio",
        "derived",
        "EBITDA divided by revenue from operations.",
        "ebitda / revenue_from_operations",
    ),
    "net_margin": MetricDefinition(
        "net_margin",
        "Net margin",
        "ratio",
        "derived",
        "Profit for the period divided by revenue from operations.",
        "profit_for_period / revenue_from_operations",
    ),
    "tax_expense": MetricDefinition(
        "tax_expense",
        "Tax expense",
        "INR crore",
        "derived",
        "Current tax plus deferred tax.",
        "current_tax + deferred_tax",
    ),
    "revenue_yoy": MetricDefinition(
        "revenue_yoy",
        "Revenue growth (YoY)",
        "ratio",
        "derived",
        "Revenue from operations versus the same quarter one year earlier.",
        "(revenue_from_operations - prior_revenue_from_operations) / prior_revenue_from_operations",
    ),
    "net_profit_yoy": MetricDefinition(
        "net_profit_yoy",
        "Net profit growth (YoY)",
        "ratio",
        "derived",
        "Profit for the period versus the same quarter one year earlier.",
        "(profit_for_period - prior_profit_for_period) / prior_profit_for_period",
    ),
    "eps_yoy": MetricDefinition(
        "eps_yoy",
        "Basic EPS growth (YoY)",
        "ratio",
        "derived",
        "Basic EPS versus the same quarter one year earlier.",
        "(basic_eps - prior_basic_eps) / prior_basic_eps",
    ),
}

REPORTED_METRICS = tuple(k for k, v in METRICS.items() if v.kind == "reported")
DERIVED_METRICS = tuple(k for k, v in METRICS.items() if v.kind == "derived")
DISPLAY_METRICS = (
    "revenue_from_operations",
    "ebitda",
    "ebitda_margin",
    "profit_for_period",
    "net_margin",
    "basic_eps",
)


def _value(period: FundamentalPeriod, metric: str) -> float | None:
    return period.value(metric)


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def _growth(current: float | None, prior: float | None) -> float | None:
    if current is None or prior is None or prior <= 0:
        return None
    return (current - prior) / prior


def compute_period(
    period: FundamentalPeriod,
    prior: FundamentalPeriod | None = None,
) -> dict[str, dict[str, Any]]:
    """Return reported and derived metrics with their calculation lineage.

    A missing input produces ``value=None``. It never produces zero and never
    falls back to a different period.
    """
    revenue = _value(period, "revenue_from_operations")
    total_expenses = _value(period, "total_expenses")
    depreciation = _value(period, "depreciation_and_amortization")
    finance_cost = _value(period, "finance_cost")
    profit = _value(period, "profit_for_period")
    current_tax = _value(period, "current_tax")
    deferred_tax = _value(period, "deferred_tax")

    ebitda = None
    if None not in (revenue, total_expenses, depreciation, finance_cost):
        ebitda = revenue - (total_expenses - depreciation - finance_cost)

    tax_expense = None
    if current_tax is not None and deferred_tax is not None:
        tax_expense = current_tax + deferred_tax

    out: dict[str, dict[str, Any]] = {}
    for key in REPORTED_METRICS:
        fact = period.fact(key)
        out[key] = {
            "metric": key,
            "value": None if fact is None else fact.value,
            "unit": METRICS[key].unit,
            "kind": "reported",
            "formula": None,
            "inputs": {},
            "source_row": None if fact is None else fact.source_row,
            "source_column": None if fact is None else fact.source_column,
            "quality": ["MISSING_FUNDAMENTAL"] if fact is None else fact.quality,
        }

    out["ebitda"] = {
        "metric": "ebitda",
        "value": ebitda,
        "unit": METRICS["ebitda"].unit,
        "kind": "derived",
        "formula": METRICS["ebitda"].formula,
        "inputs": {
            "revenue_from_operations": revenue,
            "total_expenses": total_expenses,
            "depreciation_and_amortization": depreciation,
            "finance_cost": finance_cost,
        },
        "quality": ["VALID"] if ebitda is not None else ["MISSING_FUNDAMENTAL"],
    }
    out["ebitda_margin"] = {
        "metric": "ebitda_margin",
        "value": _ratio(ebitda, revenue),
        "unit": METRICS["ebitda_margin"].unit,
        "kind": "derived",
        "formula": METRICS["ebitda_margin"].formula,
        "inputs": {"ebitda": ebitda, "revenue_from_operations": revenue},
        "quality": ["VALID"] if ebitda is not None and revenue else ["MISSING_FUNDAMENTAL"],
    }
    out["net_margin"] = {
        "metric": "net_margin",
        "value": _ratio(profit, revenue),
        "unit": METRICS["net_margin"].unit,
        "kind": "derived",
        "formula": METRICS["net_margin"].formula,
        "inputs": {"profit_for_period": profit, "revenue_from_operations": revenue},
        "quality": ["VALID"] if profit is not None and revenue else ["MISSING_FUNDAMENTAL"],
    }
    out["tax_expense"] = {
        "metric": "tax_expense",
        "value": tax_expense,
        "unit": METRICS["tax_expense"].unit,
        "kind": "derived",
        "formula": METRICS["tax_expense"].formula,
        "inputs": {"current_tax": current_tax, "deferred_tax": deferred_tax},
        "quality": ["VALID"] if tax_expense is not None else ["MISSING_FUNDAMENTAL"],
    }

    prior_revenue = None if prior is None else prior.value("revenue_from_operations")
    prior_profit = None if prior is None else prior.value("profit_for_period")
    prior_eps = None if prior is None else prior.value("basic_eps")
    out["revenue_yoy"] = {
        "metric": "revenue_yoy",
        "value": _growth(revenue, prior_revenue),
        "unit": METRICS["revenue_yoy"].unit,
        "kind": "derived",
        "formula": METRICS["revenue_yoy"].formula,
        "inputs": {
            "revenue_from_operations": revenue,
            "prior_revenue_from_operations": prior_revenue,
        },
        "prior_period_id": None if prior is None else prior.period_id,
        "quality": ["VALID"] if prior is not None and _growth(revenue, prior_revenue) is not None else ["MISSING_FUNDAMENTAL"],
    }
    out["net_profit_yoy"] = {
        "metric": "net_profit_yoy",
        "value": _growth(profit, prior_profit),
        "unit": METRICS["net_profit_yoy"].unit,
        "kind": "derived",
        "formula": METRICS["net_profit_yoy"].formula,
        "inputs": {
            "profit_for_period": profit,
            "prior_profit_for_period": prior_profit,
        },
        "prior_period_id": None if prior is None else prior.period_id,
        "quality": ["VALID"] if prior is not None and _growth(profit, prior_profit) is not None else ["MISSING_FUNDAMENTAL"],
    }
    out["eps_yoy"] = {
        "metric": "eps_yoy",
        "value": _growth(_value(period, "basic_eps"), prior_eps),
        "unit": METRICS["eps_yoy"].unit,
        "kind": "derived",
        "formula": METRICS["eps_yoy"].formula,
        "inputs": {
            "basic_eps": _value(period, "basic_eps"),
            "prior_basic_eps": prior_eps,
        },
        "prior_period_id": None if prior is None else prior.period_id,
        "quality": ["VALID"] if prior is not None and _growth(_value(period, "basic_eps"), prior_eps) is not None else ["MISSING_FUNDAMENTAL"],
    }
    return out


def format_metric(key: str, value: float | None) -> str:
    if value is None:
        return "n/a"
    unit = METRICS[key].unit
    if unit == "ratio":
        return f"{value * 100:+.2f}%"
    if unit == "INR per share":
        return f"₹{value:,.2f}"
    return f"₹{value:,.0f} crore"
