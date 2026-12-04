from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient

import backend.api.main as api_main
from backend.agent.claims import Answer, Claim, check
from backend.data.providers.synthetic import SyntheticProvider
from backend.data.storage import BarStore
from backend.evidence.envelope import Evidence, Provenance
from backend.fundamentals.service import FundamentalsService
from backend.fundamentals.store import FundamentalsStore, FundamentalsUnavailable
from backend.services.market import MarketService
from backend.tools.catalog import BY_NAME, call_tool


@pytest.fixture()
def service():
    return FundamentalsService()


@pytest.fixture()
def svc(tmp_path):
    return MarketService(provider=SyntheticProvider(), store=BarStore(tmp_path))


def test_dataset_is_complete_and_traceable(service):
    dataset = service.dataset("INFY")
    assert dataset.symbol == "INFY"
    assert dataset.company == "Infosys Limited"
    assert len(dataset.periods) == 8
    originals = [p for p in dataset.periods if p.restatement_status == "original"]
    comparatives = [p for p in dataset.periods if p.restatement_status == "comparative_as_reported"]
    assert len(originals) == 4
    assert len(comparatives) == 4
    for period in dataset.periods:
        assert period.filed_at >= period.end
        assert period.source.exhibit_url.startswith("https://www.sec.gov/")
        assert len(period.source.exhibit_sha256) == 64
        assert period.source.rights
        assert period.facts
        for fact in period.facts.values():
            assert fact.source_row
            assert fact.source_column
            assert fact.unit


def test_reported_statement_arithmetic_holds(service):
    for period in service.dataset("INFY").periods:
        revenue = period.value("revenue_from_operations")
        other_income = period.value("other_income")
        total_income = period.value("total_income")
        total_expenses = period.value("total_expenses")
        pbt = period.value("profit_before_tax")
        pbet = period.value("profit_before_exceptional_item_and_tax")
        exceptional = period.value("exceptional_item")
        current_tax = period.value("current_tax")
        deferred_tax = period.value("deferred_tax")
        profit = period.value("profit_for_period")

        assert revenue is not None and other_income is not None
        assert total_income == pytest.approx(revenue + other_income)
        assert pbt is not None and total_expenses is not None
        before_exceptional = total_income - total_expenses
        if pbet is not None:
            assert before_exceptional == pytest.approx(pbet)
            assert pbet - (exceptional or 0) == pytest.approx(pbt)
        else:
            assert before_exceptional == pytest.approx(pbt)
        assert current_tax is not None and deferred_tax is not None
        assert profit == pytest.approx(pbt - current_tax - deferred_tax)


def test_ebitda_and_margins_are_computed_with_lineage(service):
    series, _ = service.series("INFY", as_of=date(2026, 12, 4))
    latest = series.data["periods"][-1]
    metrics = latest["metrics"]

    assert latest["period_id"] == "FY27Q2"
    assert latest["values"]["revenue_from_operations"] == 49244.0
    assert metrics["ebitda"]["value"] == pytest.approx(11689.0)
    assert metrics["ebitda_margin"]["value"] == pytest.approx(11689.0 / 49244.0)
    assert metrics["net_margin"]["value"] == pytest.approx(7838.0 / 49244.0)
    assert metrics["ebitda"]["formula"] == (
        "revenue_from_operations - (total_expenses - depreciation_and_amortization - finance_cost)"
    )
    assert metrics["ebitda"]["inputs"]["finance_cost"] == 115.0


def test_yoy_uses_the_same_quarter_prior_year(service):
    series, _ = service.series("INFY", as_of=date(2026, 12, 4))
    latest = series.data["periods"][-1]
    values = latest["values"]

    assert values["revenue_yoy"] == pytest.approx((49244.0 - 44490.0) / 44490.0)
    assert values["net_profit_yoy"] == pytest.approx((7838.0 - 7375.0) / 7375.0)
    assert values["eps_yoy"] == pytest.approx((19.32 - 17.76) / 17.76)
    assert latest["metrics"]["revenue_yoy"]["prior_period_id"] == "FY26Q2"


def test_point_in_time_excludes_a_period_before_its_filing(service):
    before_q2 = service.series("INFY", as_of=date(2026, 10, 1))[0]
    assert before_q2.data["latest_period"] == "FY27Q1"
    assert [row["period_id"] for row in before_q2.data["periods"]] == [
        "FY26Q3",
        "FY26Q4",
        "FY27Q1",
    ]

    with pytest.raises(FundamentalsUnavailable):
        service.series("INFY", as_of=date(2026, 1, 1))


def test_missing_fact_is_flagged_and_never_becomes_zero(service):
    dataset = service.dataset("INFY")
    latest = dataset.by_period_id("FY27Q2")
    assert latest is not None
    fact = latest.fact("exceptional_item")
    assert fact is not None
    assert fact.value is None
    assert "MISSING_FUNDAMENTAL" in fact.quality

    series, _ = service.series("INFY", as_of=date(2026, 12, 4))
    latest_row = series.data["periods"][-1]
    assert latest_row["values"]["exceptional_item"] is None
    assert latest_row["values"]["exceptional_item"] != 0


def test_brief_claims_survive_the_citation_checker(service):
    brief, evidence = service.brief("INFY", as_of=date(2026, 12, 4))
    answer = Answer(claims=[Claim(**claim) for claim in brief.data["claims"]])
    report = check(answer, evidence)
    assert report.ok, report.summary()
    assert brief.data["markdown"].startswith("# INFY")
    assert "## Four-quarter trend" in brief.data["markdown"]
    assert "not investment advice" in brief.data["markdown"]
    assert "Impact of Labour Codes" in brief.data["markdown"]
    assert "1,289" in brief.data["markdown"]
    assert brief.data["latest"]["revenue_from_operations"] == 49244.0


def test_brief_with_a_single_period_does_not_invent_a_trend(service):
    brief, evidence = service.brief("INFY", as_of=date(2026, 7, 28), limit=1)
    assert brief.data["latest_period"] == "FY27Q1"
    assert "## Reported period" in brief.data["markdown"]
    assert "## Four-quarter trend" not in brief.data["markdown"]
    assert "Not enough reported periods to describe a trend." in brief.data["markdown"]
    answer = Answer(claims=[Claim(**claim) for claim in brief.data["claims"]])
    assert check(answer, evidence).ok


def test_brief_accepts_a_point_in_time_market_quote(service):
    quote = Evidence.mint(
        kind="quote",
        data={
            "symbol": "INFY",
            "last": 1500.0,
            "date": "2026-12-01",
            "return_20d": 0.05,
            "max_drawdown_1y": -0.2,
        },
        provenance=Provenance(
            source="test_quote",
            as_of=datetime(2026, 12, 1, 18, 30, tzinfo=UTC),
        ),
        key="quote:INFY:test",
    )

    class StubMarket:
        def quote(self, symbol, as_of=None):
            assert symbol == "INFY"
            return quote

    brief, evidence = FundamentalsService(market=StubMarket()).brief(
        "INFY", as_of=date(2026, 12, 4)
    )
    assert "## Market context" in brief.data["markdown"]
    assert "1,500.00" in brief.data["markdown"]
    assert quote.id in brief.data["evidence_ids"]
    answer = Answer(claims=[Claim(**claim) for claim in brief.data["claims"]])
    assert check(answer, evidence).ok


def test_unknown_symbol_is_an_explicit_unavailable_state(service):
    with pytest.raises(FundamentalsUnavailable, match="covered symbols"):
        service.dataset("NOPE")


def test_store_rejects_path_like_symbols(tmp_path):
    store = FundamentalsStore(tmp_path)
    with pytest.raises(FundamentalsUnavailable, match="invalid symbol"):
        store.load("../../etc/passwd")


def test_corrupt_dataset_is_an_explicit_coverage_error(tmp_path):
    (tmp_path / "BAD.json").write_text("{not json")
    service = FundamentalsService(store=FundamentalsStore(tmp_path))
    with pytest.raises(FundamentalsUnavailable, match="BAD"):
        service.covered()


def test_tool_catalog_exposes_fundamentals_and_brief(svc):
    assert "get_fundamentals" in BY_NAME
    assert "get_fundamental_brief" in BY_NAME

    fundamentals = call_tool("get_fundamentals", {"symbol": "INFY"}, svc)
    assert fundamentals["ok"] is True
    assert fundamentals["data"]["latest_period"] == "FY27Q2"
    assert len(fundamentals["evidence_ids"]) == 5

    brief = call_tool("get_fundamental_brief", {"symbol": "INFY"}, svc)
    assert brief["ok"] is True
    assert brief["data"]["claims"]
    assert brief["data"]["evidence_ids"]


def test_api_fundamentals_and_brief_endpoints(tmp_path, monkeypatch):
    svc = MarketService(provider=SyntheticProvider(), store=BarStore(tmp_path))
    monkeypatch.setattr(api_main, "_service", svc)
    client = TestClient(api_main.app)

    series = client.get("/api/v1/fundamentals/INFY", params={"as_of": "2026-12-04"})
    assert series.status_code == 200
    body = series.json()
    assert body["data"]["latest_period"] == "FY27Q2"
    assert body["evidence_ids"]

    brief = client.get("/api/v1/fundamentals/INFY/brief", params={"as_of": "2026-12-04"})
    assert brief.status_code == 200
    assert brief.json()["data"]["markdown"].startswith("# INFY")

    unknown = client.get("/api/v1/fundamentals/NOPE")
    assert unknown.status_code == 404
    assert unknown.json()["detail"]["code"] == "no_data"

    pdf = client.get("/api/v1/fundamentals/INFY/brief/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
