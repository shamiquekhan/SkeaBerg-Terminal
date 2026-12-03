from datetime import date

import pytest

from backend.data.providers.synthetic import SyntheticProvider
from backend.data.storage import BarStore
from backend.portfolio.holdings import HoldingsError, parse_holdings_csv, sample_portfolio
from backend.portfolio.risk import PortfolioError, analyse
from backend.services.market import MarketService

CSV = "symbol,quantity,avg_cost\nRELIANCE,50,2400\nHDFCBANK,80,1500\nITC,200,420\n"


@pytest.fixture()
def market(tmp_path):
    return MarketService(provider=SyntheticProvider(), store=BarStore(tmp_path / "bars"))


def test_parse_valid_csv():
    portfolio = parse_holdings_csv(CSV)
    assert len(portfolio.holdings) == 3
    assert portfolio.holdings[0].sector == "Energy"
    assert portfolio.holdings[0].cost_basis == pytest.approx(120_000)


def test_unknown_symbol_is_rejected():
    with pytest.raises(HoldingsError, match="instrument master"):
        parse_holdings_csv("symbol,quantity\nNOPE,10\n")


def test_missing_column_is_rejected():
    with pytest.raises(HoldingsError, match="missing required"):
        parse_holdings_csv("symbol,qty\nRELIANCE,10\n")


def test_negative_quantity_is_rejected():
    with pytest.raises(HoldingsError, match="quantity must be positive"):
        parse_holdings_csv("symbol,quantity\nRELIANCE,-5\n")


def test_risk_evidence_is_complete(market):
    portfolio = parse_holdings_csv(CSV)
    ev = analyse(market, portfolio, as_of=date(2026, 12, 1))
    d = ev.data

    assert ev.kind == "risk"
    assert d["investable_value"] > 0
    assert abs(sum(d["weights"].values())) <= 1.0 + 1e-9
    assert abs(sum(d["sector_exposure"].values()) - sum(d["weights"].values())) < 1e-6
    assert 0 < d["concentration_hhi"] <= 1
    assert d["top5_share"] <= 1
    assert d["ann_volatility"] is not None and d["ann_volatility"] > 0
    assert d["var_95_daily"] is not None
    assert d["cvar_95_daily"] >= d["var_95_daily"]
    assert d["max_drawdown"] <= 0
    assert d["beta_vs_benchmark"] is not None
    assert set(d["stress_scenarios"]) == {
        "broad market -10%",
        "sector shock -15%",
        "volatility spike -7.5%",
    }
    assert any("not a maximum loss" in lim for lim in ev.provenance.limitations)


def test_empty_portfolio_is_rejected(market):
    empty = parse_holdings_csv(CSV)
    empty.holdings = []
    with pytest.raises(PortfolioError):
        analyse(market, empty, as_of=date(2026, 12, 1))


def test_sample_portfolio_is_valid():
    assert len(sample_portfolio().holdings) == 4
