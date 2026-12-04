"""The tool catalog.

One definition, three consumers: the HTTP API, the MCP server and the agent.
Adding a capability here makes it available to all three at once, which is the
point (guide SS4.1). Every handler returns the standard evidence envelope.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from backend.core.logging import get_logger
from backend.data.validation import DataQualityError
from backend.regime.service import RegimeUnavailable
from backend.services.market import LiveDataUnavailable, MarketService, UnknownInstrument

ToolHandler = Callable[[MarketService, dict[str, Any]], dict[str, Any]]
logger = get_logger("tools")


def _parse_date(value: Any, default: date) -> date:
    if value in (None, ""):
        return default
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _search(svc: MarketService, args: dict[str, Any]) -> dict:
    query = str(args.get("query", ""))
    limit = int(args.get("limit", 20))
    items = svc.search(query, limit)
    return {"ok": True, "data": items, "evidence": [], "evidence_ids": []}


def _instrument(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.evidence.envelope import envelope

    return envelope(svc.instrument(str(args["symbol"])))


def _prices(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.evidence.envelope import envelope

    end = _parse_date(args.get("end"), date.today())
    start = _parse_date(args.get("start"), end - timedelta(days=365))
    adjust = str(args.get("adjust") or "raw").lower()
    if adjust not in {"raw", "adjusted"}:
        raise ValueError("adjust must be 'raw' or 'adjusted'")
    as_of = args.get("as_of")
    return envelope(
        svc.bars(
            str(args["symbol"]),
            start,
            end,
            adjust=adjust,  # type: ignore[arg-type]
            as_of=_parse_date(as_of, end) if as_of else None,
        )
    )


def _quality(svc: MarketService, args: dict[str, Any]) -> dict:
    start = args.get("start")
    end = args.get("end")
    return {
        "ok": True,
        "data": svc.quality(
            str(args["symbol"]),
            _parse_date(start, date(2000, 1, 1)) if start else None,
            _parse_date(end, date.today()) if end else None,
        ),
        "evidence": [],
        "evidence_ids": [],
    }


def _backtest(svc: MarketService, args: dict[str, Any]) -> dict:
    import pandas as pd

    from backend.backtest.engine import BacktestConfig, run_backtest, walk_forward
    from backend.backtest.strategies import build
    from backend.evidence.envelope import Evidence, Provenance, envelope, utcnow

    symbol = str(args["symbol"])
    end = _parse_date(args.get("end"), date.today())
    start = _parse_date(args.get("start"), end - timedelta(days=365 * 3))
    config = BacktestConfig(
        initial_capital=float(args.get("initial_capital", 1_000_000)),
        cost_bps=float(args.get("cost_bps", 10)),
        slippage_bps=float(args.get("slippage_bps", 5)),
    )
    spec = args.get("strategy") or {"name": "sma_crossover", "params": {"fast": 20, "slow": 60}}
    if isinstance(spec, str):
        spec = {"name": spec, "params": {}}

    evidence_bars = svc.bars(symbol, start, end)
    bars = pd.DataFrame(evidence_bars.data["bars"])

    signal = build(spec, bars)
    result = run_backtest(bars, signal, config)

    payload: dict[str, Any] = {
        "strategy": spec.get("name"),
        "params": spec.get("params", {}),
        "symbol": symbol.upper(),
        "window": {"start": str(bars["date"].iloc[0]), "end": str(bars["date"].iloc[-1])},
        "metrics": result.metrics,
        "dates": result.dates,
        "equity": result.equity,
        "config": result.config,
        "limitations": result.limitations,
    }

    if args.get("walk_forward"):
        grid = args.get("param_grid") or [
            {"fast": 10, "slow": 40},
            {"fast": 20, "slow": 60},
            {"fast": 40, "slow": 120},
        ]
        from backend.backtest import strategies as strategy_module
        from backend.backtest.strategies import STRATEGIES  # noqa: F401

        strategy_fn = getattr(strategy_module, spec.get("name", "sma_crossover"))
        payload["walk_forward"] = walk_forward(
            bars, grid, strategy_fn, folds=int(args.get("folds", 3)), config=config
        )
        payload["verdict"] = payload["walk_forward"]["verdict"]
    else:
        payload["verdict"] = "single_run"

    provenance = Provenance(
        source="backtest:engine-v1",
        source_ref=f"bars/{symbol.upper()}.parquet",
        as_of=utcnow(),
        quality=evidence_bars.provenance.quality,
        limitations=result.limitations
        + ["a single run is not evidence; require walk-forward and a holdout"],
    )
    evidence = Evidence.mint(
        kind="backtest",
        data=payload,
        provenance=provenance,
        key=f"bt:{symbol.upper()}:{spec.get('name')}:{payload['window']['start']}:{payload['window']['end']}:{args.get('cost_bps', 10)}",
    )
    return envelope(evidence)


def _portfolio(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.evidence.envelope import envelope
    from backend.portfolio.holdings import parse_holdings_csv
    from backend.portfolio.risk import analyse

    portfolio = parse_holdings_csv(str(args["holdings"]), str(args.get("name", "portfolio")))
    if args.get("cash"):
        portfolio.cash = float(args["cash"])
    as_of = _parse_date(args.get("as_of"), date.today())
    return envelope(
        analyse(svc, portfolio, as_of, benchmark=str(args.get("benchmark") or portfolio.benchmark))
    )


def _memo(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.evidence.envelope import envelope
    from backend.regime.service import RegimeService, RegimeUnavailable
    from backend.research.memo import build_memo
    from backend.sentiment.service import NewsService

    symbol = str(args["symbol"])
    as_of = _parse_date(args.get("as_of"), date.today())
    quote = svc.quote(symbol, as_of=as_of)

    regime = None
    try:
        regime = RegimeService(svc).infer(symbol, as_of=None)
    except (RegimeUnavailable, LookupError, ValueError):
        regime = None

    try:
        sentiment = NewsService().sentiment(symbol)
    except Exception:  # noqa: BLE001 - a memo without news is still a memo
        sentiment = None

    memo = build_memo(symbol=symbol, as_of=as_of, quote=quote, regime=regime, sentiment=sentiment)
    return envelope(memo)


def _evidence_envelope(primary, evidence: list) -> dict:
    return {
        "ok": True,
        "data": primary.data,
        "evidence": [item.model_dump(mode="json") for item in evidence],
        "evidence_ids": [item.id for item in evidence],
    }


def _fundamentals(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.fundamentals.service import FundamentalsService

    as_of = _parse_date(args.get("as_of"), date.today()) if args.get("as_of") else None
    series, periods = FundamentalsService(market=svc).series(
        str(args["symbol"]), as_of=as_of
    )
    return _evidence_envelope(series, [series, *periods])


def _fundamental_brief(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.fundamentals.service import FundamentalsService

    as_of = _parse_date(args.get("as_of"), date.today()) if args.get("as_of") else None
    brief, evidence = FundamentalsService(market=svc).brief(
        str(args["symbol"]), as_of=as_of
    )
    return _evidence_envelope(brief, evidence)


def _news(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.sentiment.service import NewsService

    svc.instrument(str(args["symbol"]))  # reject unknown instruments early
    start = args.get("start")
    end = args.get("end")
    items = NewsService().articles(
        str(args["symbol"]),
        _parse_date(start, date(2000, 1, 1)) if start else None,
        _parse_date(end, date.today()) if end else None,
    )
    return {
        "ok": True,
        "data": [
            {
                "title": a.title,
                "publisher": a.publisher,
                "url": a.url,
                "published_at": a.published_at.isoformat(),
                "sentiment": a.sentiment,
                "entities": a.entities,
            }
            for a in items[:50]
        ],
        "evidence": [],
        "evidence_ids": [],
    }


def _sentiment(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.evidence.envelope import envelope
    from backend.sentiment.service import NewsService

    svc.instrument(str(args["symbol"]))
    start = args.get("start")
    end = args.get("end")
    evidence = NewsService().sentiment(
        str(args["symbol"]),
        _parse_date(start, date(2000, 1, 1)) if start else None,
        _parse_date(end, date.today()) if end else None,
    )
    return envelope(evidence)


def _regime(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.evidence.envelope import envelope
    from backend.regime.service import RegimeService

    as_of = args.get("as_of")
    service = RegimeService(svc)
    evidence = service.infer(
        str(args["symbol"]),
        _parse_date(as_of, date.today()) if as_of else None,
    )
    return envelope(evidence)


def _quote(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.evidence.envelope import envelope

    as_of = args.get("as_of")
    return envelope(svc.quote(str(args["symbol"]), _parse_date(as_of, date.today()) if as_of else None))


def _live_quote(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.evidence.envelope import envelope

    return envelope(svc.live_quote(str(args["symbol"])))


def _quotes(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.evidence.envelope import envelope

    raw = str(args.get("symbols") or "")
    symbols = [s.strip().upper() for s in raw.split(",") if s.strip()]
    if not symbols:
        raise ValueError("symbols must be a non-empty comma-separated list")
    if len(symbols) > 100:
        raise ValueError("at most 100 symbols per batch")

    evidence, missing = svc.quotes(symbols)
    if not evidence:
        raise LookupError("no quotes available for the requested symbols")
    payload = envelope(evidence)
    payload["missing"] = missing
    return payload


def _intraday(svc: MarketService, args: dict[str, Any]) -> dict:
    from backend.evidence.envelope import envelope

    return envelope(
        svc.intraday(
            str(args["symbol"]),
            period=str(args.get("period") or "1d"),
            interval=str(args.get("interval") or "1m"),
        )
    )


TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_instruments",
        "description": "Search the instrument master by symbol, company name or sector.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "symbol prefix or name fragment; empty lists the universe",
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
            "required": [],
        },
        "handler": _search,
    },
    {
        "name": "get_instrument",
        "description": "Canonical identity for a listed instrument (exchange, sector, currency).",
        "input_schema": {
            "type": "object",
            "properties": {"symbol": {"type": "string"}},
            "required": ["symbol"],
        },
        "handler": _instrument,
    },
    {
        "name": "get_prices",
        "description": (
            "Daily OHLCV bars for an instrument. Returns provenance, data-quality flags "
            "and stated limitations alongside the series."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "start": {"type": "string", "description": "YYYY-MM-DD, default 1 year ago"},
                "end": {"type": "string", "description": "YYYY-MM-DD, default today"},
                "adjust": {
                    "type": "string",
                    "enum": ["raw", "adjusted"],
                    "default": "raw",
                    "description": "'adjusted' applies recorded splits/bonuses; dividends are excluded",
                },
                "as_of": {
                    "type": "string",
                    "description": "YYYY-MM-DD knowledge cut-off; actions after this date are ignored",
                },
            },
            "required": ["symbol"],
        },
        "handler": _prices,
    },
    {
        "name": "get_data_quality",
        "description": (
            "Validation report for an instrument: ordering, duplicates, OHLC consistency, "
            "session gaps and unexplained price jumps, with severity."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "start": {"type": "string"},
                "end": {"type": "string"},
            },
            "required": ["symbol"],
        },
        "handler": _quality,
    },
    {
        "name": "run_backtest",
        "description": (
            "Run a cost-aware backtest with next-open fills. Optional walk-forward validation "
            "returns a verdict including 'inconclusive'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "strategy": {
                    "oneOf": [
                        {"type": "string"},
                        {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string", "enum": ["sma_crossover", "momentum", "random"]},
                                "params": {"type": "object"},
                            },
                            "required": ["name"],
                        },
                    ],
                    "description": "strategy name or {name, params}",
                },
                "start": {"type": "string"},
                "end": {"type": "string"},
                "cost_bps": {"type": "number", "default": 10},
                "slippage_bps": {"type": "number", "default": 5},
                "walk_forward": {"type": "boolean", "default": False},
                "param_grid": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["symbol"],
        },
        "handler": _backtest,
    },
    {
        "name": "get_portfolio_risk",
        "description": (
            "Risk report for a holdings CSV: weights, concentration, sector exposure, "
            "volatility, beta, drawdown, historical VaR/CVaR and stress scenarios."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "holdings": {"type": "string", "description": "CSV text: symbol,quantity,avg_cost"},
                "as_of": {"type": "string"},
                "benchmark": {"type": "string", "default": "NIFTY50"},
                "cash": {"type": "number"},
            },
            "required": ["holdings"],
        },
        "handler": _portfolio,
    },
    {
        "name": "get_research_memo",
        "description": (
            "Evidence-backed research memo for a symbol, generated from quote, regime and "
            "sentiment records. Every figure is cited."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "as_of": {"type": "string"},
            },
            "required": ["symbol"],
        },
        "handler": _memo,
    },
    {
        "name": "get_fundamentals",
        "description": (
            "Reported quarterly fundamentals from a traceable filing dataset, with "
            "period, basis, units, filing date, source row/column and derived metrics. "
            "Currently covers Infosys (INFY) from SEC 6-K Ind AS consolidated filings."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "as_of": {
                    "type": "string",
                    "description": "YYYY-MM-DD knowledge cut-off; only periods filed on or before this date are returned",
                },
            },
            "required": ["symbol"],
        },
        "handler": _fundamentals,
    },
    {
        "name": "get_fundamental_brief",
        "description": (
            "Deterministic, cited company brief built from reported fundamentals plus "
            "optional point-in-time market context. Every numeric claim carries an "
            "evidence id. Currently covers Infosys (INFY)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "as_of": {"type": "string", "description": "YYYY-MM-DD knowledge cut-off"},
            },
            "required": ["symbol"],
        },
        "handler": _fundamental_brief,
    },
    {
        "name": "get_news",
        "description": "Recent ingested articles linked to an instrument, with per-article sentiment.",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "start": {"type": "string"},
                "end": {"type": "string"},
            },
            "required": ["symbol"],
        },
        "handler": _news,
    },
    {
        "name": "get_news_sentiment",
        "description": (
            "Aggregated sentiment for an instrument: weighted score, article count, effective "
            "sample size, dispersion and the share of uncertain classifications."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "start": {"type": "string"},
                "end": {"type": "string"},
            },
            "required": ["symbol"],
        },
        "handler": _sentiment,
    },
    {
        "name": "get_regime",
        "description": (
            "Market regime state with filtered posterior probabilities, the transition row "
            "for the current state, and the model version. Causal: no future data is used."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "as_of": {"type": "string", "description": "YYYY-MM-DD; requires a model trained before this date"},
            },
            "required": ["symbol"],
        },
        "handler": _regime,
    },
    {
        "name": "get_quote",
        "description": (
            "Last available close plus trailing return, realised volatility and drawdown "
            "for an instrument, as of a given date."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "as_of": {"type": "string", "description": "YYYY-MM-DD, default today"},
            },
            "required": ["symbol"],
        },
        "handler": _quote,
    },
    {
        "name": "get_quotes",
        "description": (
            "Batch EOD quotes for up to 100 instruments. Returns one evidence record per "
            "available symbol plus a 'missing' list; unknown symbols do not abort the batch."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbols": {
                    "type": "string",
                    "description": "comma-separated symbols, e.g. RELIANCE,TCS,INFY",
                }
            },
            "required": ["symbols"],
        },
        "handler": _quotes,
    },
    {
        "name": "get_live_quote",
        "description": (
            "Last trade from the live overlay (Yahoo Finance or Indian-Stock-Market-API), "
            "with timestamp, previous close, change and an explicit freshness flag. "
            "Never falls back to synthetic data."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"symbol": {"type": "string"}},
            "required": ["symbol"],
        },
        "handler": _live_quote,
    },
    {
        "name": "get_intraday",
        "description": (
            "Intraday OHLCV bars from the live overlay. Not stored; use for a live chart. "
            "The response carries the source timestamp and limitations."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "period": {
                    "type": "string",
                    "enum": ["1d", "5d", "1mo", "3mo"],
                    "default": "1d",
                },
                "interval": {
                    "type": "string",
                    "enum": ["1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h"],
                    "default": "1m",
                },
            },
            "required": ["symbol"],
        },
        "handler": _intraday,
    },
]

BY_NAME: dict[str, dict[str, Any]] = {t["name"]: t for t in TOOLS}

READ_ONLY_TOOLS = frozenset(BY_NAME)


class ToolError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _log_tool(name: str, started: float, status: str, error: str | None = None) -> None:
    extra = {
        "tool": name,
        "status": status,
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
    }
    if error:
        extra["error"] = error
    if status == "ok":
        logger.info("tool_call", extra=extra)
    else:
        logger.warning("tool_call", extra=extra)


def call_tool(name: str, args: dict[str, Any] | None, svc: MarketService | None = None) -> dict[str, Any]:
    """Dispatch a tool call. All failures become structured errors, never tracebacks."""
    tool = BY_NAME.get(name)
    if tool is None:
        raise ToolError("unknown_tool", f"no such tool: {name}")
    handler: ToolHandler = tool["handler"]
    service = svc or MarketService()

    required = tool["input_schema"].get("required", [])
    payload = args or {}
    missing = [k for k in required if payload.get(k) in (None, "")]
    if missing:
        raise ToolError("invalid_arguments", f"missing required argument(s): {', '.join(missing)}")

    started = time.perf_counter()
    try:
        result = handler(service, payload)
    except UnknownInstrument as exc:
        _log_tool(name, started, "error", "unknown_instrument")
        raise ToolError("unknown_instrument", str(exc)) from exc
    except DataQualityError as exc:
        _log_tool(name, started, "error", "data_quality")
        raise ToolError("data_quality", str(exc)) from exc
    except RegimeUnavailable as exc:
        _log_tool(name, started, "error", "regime_unavailable")
        raise ToolError("regime_unavailable", str(exc)) from exc
    except LiveDataUnavailable as exc:
        _log_tool(name, started, "error", "live_unavailable")
        raise ToolError("live_unavailable", str(exc)) from exc
    except LookupError as exc:
        _log_tool(name, started, "error", "no_data")
        raise ToolError("no_data", str(exc)) from exc
    except ValueError as exc:
        _log_tool(name, started, "error", "invalid_arguments")
        raise ToolError("invalid_arguments", str(exc)) from exc

    _log_tool(name, started, "ok")
    return result


def mcp_tool_list() -> list[dict[str, Any]]:
    """MCP tools/list payload shape."""
    return [
        {"name": t["name"], "description": t["description"], "inputSchema": t["input_schema"]}
        for t in TOOLS
    ]
