from io import StringIO

import pytest
from fastapi.testclient import TestClient

import backend.api.main as api_main
from backend.data.providers.synthetic import SyntheticProvider
from backend.data.storage import BarStore
from backend.mcp_server import handle, serve
from backend.services.market import MarketService


@pytest.fixture()
def svc(tmp_path):
    return MarketService(provider=SyntheticProvider(), store=BarStore(tmp_path))


@pytest.fixture()
def client(svc):
    api_main._service = svc
    return TestClient(api_main.app)


def test_health(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_search_returns_universe_rows(client):
    r = client.get("/api/v1/instruments", params={"q": "REL"})
    assert r.status_code == 200
    assert r.json()["data"][0]["symbol"] == "RELIANCE"


def test_quote_endpoint_returns_envelope(client):
    r = client.get("/api/v1/market/quote/RELIANCE", params={"as_of": "2026-12-01"})
    body = r.json()
    assert r.status_code == 200
    assert body["evidence_ids"], "every numeric response must cite evidence"
    assert body["evidence"][0]["provenance"]["source"] == "synthetic"
    assert body["data"]["symbol"] == "RELIANCE"


def test_unknown_instrument_is_404(client):
    r = client.get("/api/v1/market/quote/NOPE")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "unknown_instrument"


def test_bars_endpoint(client):
    r = client.get("/api/v1/market/bars", params={"symbol": "INFY", "start": "2026-01-01", "end": "2026-06-30"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["count"] > 50
    assert set(data["bars"][0]) == {"date", "open", "high", "low", "close", "volume"}


def test_bars_support_adjustment_and_as_of(client):
    r = client.get(
        "/api/v1/market/bars",
        params={"symbol": "INFY", "start": "2026-01-01", "end": "2026-06-30", "adjust": "adjusted", "as_of": "2026-03-31"},
    )
    body = r.json()["data"]
    assert r.status_code == 200
    assert body["adjust"] == "adjusted"
    assert body["end"] <= "2026-03-31"


def test_invalid_adjust_mode_is_rejected(client):
    r = client.get("/api/v1/market/bars", params={"symbol": "INFY", "adjust": "total_return"})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "invalid_arguments"


def test_batch_quotes_endpoint_skips_unknown(client):
    # Prime the local store the way the UI normally has it.
    for symbol in ("RELIANCE", "TCS"):
        client.get(
            "/api/v1/market/bars",
            params={"symbol": symbol, "start": "2025-01-01", "end": "2025-12-31"},
        )
    r = client.get(
        "/api/v1/market/quotes", params={"symbols": "RELIANCE,TCS,NOTAREAL"}
    )
    assert r.status_code == 200
    body = r.json()
    assert [row["symbol"] for row in body["data"]] == ["RELIANCE", "TCS"]
    assert body["missing"] == ["NOTAREAL"]
    assert len(body["evidence_ids"]) == 2


def test_quality_endpoint(client):
    client.get("/api/v1/market/bars", params={"symbol": "TCS", "start": "2025-01-01", "end": "2025-12-31"})
    r = client.get("/api/v1/market/quality/TCS")
    body = r.json()["data"]
    assert r.status_code == 200
    assert body["ok"] is True
    assert body["rows"] > 200
    assert "holiday_list_loaded" in body


def test_regime_endpoint_fits_and_returns_contract(client):
    fit = client.post(
        "/api/v1/regimes/runs",
        json={"symbol": "NIFTY50", "start": "2019-01-01", "end": "2023-12-31", "n_states": 3},
    )
    assert fit.status_code == 200
    assert fit.json()["data"]["n_states"] == 3

    r = client.get("/api/v1/regimes/NIFTY50")
    body = r.json()["data"]
    assert r.status_code == 200
    assert body["inference_mode"] == "causal_filter"
    assert abs(sum(body["probabilities"].values()) - 1) < 1e-6


def test_news_ingest_and_sentiment_endpoints(client):
    ingest = client.post("/api/v1/news/ingest", json={"sample": True})
    assert ingest.status_code == 200
    assert ingest.json()["data"]["total"] >= 1

    r = client.get("/api/v1/sentiment/RELIANCE")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["symbol"] == "RELIANCE"
    assert "effective_n" in data


def test_backtest_endpoint(client):
    r = client.post(
        "/api/v1/backtests",
        json={"symbol": "NIFTY50", "start": "2022-01-01", "end": "2024-12-31", "cost_bps": 10},
    )
    body = r.json()["data"]
    assert r.status_code == 200
    assert body["metrics"]["trades"] >= 0
    assert body["config"]["execution"].startswith("signal at close")


def test_portfolio_risk_endpoint(client):
    r = client.post(
        "/api/v1/portfolios/risk",
        json={"holdings": "symbol,quantity,avg_cost\nRELIANCE,10,2400\nITC,20,420\n", "as_of": "2026-12-01"},
    )
    body = r.json()["data"]
    assert r.status_code == 200
    assert body["var_95_daily"] is not None
    assert body["sector_exposure"]


def test_memo_endpoint(client):
    r = client.get("/api/v1/research/memo/RELIANCE")
    body = r.json()["data"]
    assert r.status_code == 200
    assert body["markdown"].startswith("# RELIANCE")
    assert body["evidence_ids"]


def test_assistant_endpoint_returns_audited_answer(client):
    r = client.post("/api/v1/assistant/query", json={"question": "What did ITC close at?"})
    body = r.json()["data"]
    assert r.status_code == 200
    assert body["refused"] is False
    assert body["citation_report"]["ok"] is True
    assert body["claims"][0]["evidence_ids"]
    assert "[" in body["answer"]


def test_assistant_refusal_is_marked(client):
    r = client.post("/api/v1/assistant/query", json={"question": "should i buy ITC"})
    body = r.json()["data"]
    assert body["refused"] is True
    assert body["refusal_reason"]


# ---------------------------------------------------------------- MCP surface
def test_mcp_lists_the_same_tools_as_the_api(client):
    api_tools = {t["name"] for t in client.get("/api/v1/tools").json()["data"]}
    resp = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    mcp_tools = {t["name"] for t in resp["result"]["tools"]}
    assert api_tools == mcp_tools


def test_mcp_initialize():
    resp = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert resp["result"]["serverInfo"]["name"] == "skeaberg-terminal"
    assert "tools" in resp["result"]["capabilities"]


def test_mcp_call_returns_grounded_payload(monkeypatch, svc):
    monkeypatch.setattr("backend.tools.catalog.MarketService", lambda: svc)
    resp = handle(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "get_quote", "arguments": {"symbol": "ITC", "as_of": "2026-12-01"}},
        }
    )
    payload = resp["result"]["content"][0]["text"]
    assert '"evidence_ids"' in payload
    assert resp["result"]["isError"] is False


def test_mcp_unknown_tool_is_a_tool_error():
    resp = handle(
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "drop_tables", "arguments": {}}}
    )
    assert resp["result"]["isError"] is True


def test_mcp_stdio_roundtrip(monkeypatch, svc):
    monkeypatch.setattr("backend.tools.catalog.MarketService", lambda: svc)
    stdin = StringIO(
        '{"jsonrpc":"2.0","id":1,"method":"initialize"}\n'
        '{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
        '{"jsonrpc":"2.0","id":2,"method":"tools/list"}\n'
    )
    stdout = StringIO()
    serve(stdin, stdout)
    lines = [line for line in stdout.getvalue().splitlines() if line.strip()]
    assert len(lines) == 2, "notifications must not get a response"
    assert '"tools"' in lines[1]
