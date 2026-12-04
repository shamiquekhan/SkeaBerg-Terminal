"""HTTP API.

Thin adapters only: parse, call the tool catalog, serialise. No business logic
lives here, so the API cannot drift from what the agent can see.
"""

from __future__ import annotations

import secrets
import time
import uuid
from collections import defaultdict, deque
from datetime import date
from threading import Lock

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.core.config import settings
from backend.core.logging import get_logger
from backend.services.market import MarketService
from backend.tools.catalog import ToolError, call_tool, mcp_tool_list

app = FastAPI(
    title="Skeaberg Terminal API",
    version="0.1.0",
    description="AI-native equity research terminal. Every number carries provenance.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

logger = get_logger("api")
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)
_rate_lock = Lock()
_RATE_WINDOW_SECONDS = 60.0


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _rate_retry(key: str, limit: int) -> int | None:
    """Sliding-window limiter. Returns retry seconds when over the limit."""
    now = time.monotonic()
    with _rate_lock:
        bucket = _rate_buckets[key]
        while bucket and now - bucket[0] >= _RATE_WINDOW_SECONDS:
            bucket.popleft()
        if len(bucket) >= limit:
            return max(1, int(_RATE_WINDOW_SECONDS - (now - bucket[0])))
        bucket.append(now)
    return None


def _supplied_api_key(request: Request) -> str:
    header = request.headers.get("X-API-Key", "")
    if header:
        return header
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


@app.middleware("http")
async def audit_and_guard(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
    started = time.perf_counter()
    client = _client_key(request)
    path = request.url.path
    common = {
        "request_id": request_id,
        "method": request.method,
        "path": path,
        "client": client,
        "user_agent": request.headers.get("User-Agent", "")[:160],
    }

    limit = settings().rate_limit_per_minute
    if limit > 0:
        retry = _rate_retry(client, limit)
        if retry is not None:
            response = JSONResponse(
                status_code=429,
                content={
                    "ok": False,
                    "error": "rate_limited",
                    "message": f"rate limit exceeded; retry in {retry}s",
                },
            )
            response.headers["Retry-After"] = str(retry)
            response.headers["X-Request-ID"] = request_id
            logger.warning(
                "request rate limited",
                extra={**common, "status": 429, "duration_ms": 0},
            )
            return response

    configured_key = settings().api_key
    protected = path.startswith("/api/v1/") and path != "/api/v1/health"
    if configured_key and protected:
        supplied = _supplied_api_key(request)
        if not supplied or not secrets.compare_digest(supplied, configured_key):
            response = JSONResponse(
                status_code=401,
                content={
                    "ok": False,
                    "error": "unauthorized",
                    "message": "provide X-API-Key or Authorization: Bearer <key>",
                },
                headers={"WWW-Authenticate": "Bearer"},
            )
            response.headers["X-Request-ID"] = request_id
            logger.warning(
                "request unauthorized",
                extra={**common, "status": 401, "duration_ms": 0},
            )
            return response

    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    duration_ms = round((time.perf_counter() - started) * 1000, 1)
    logger.info(
        "request",
        extra={**common, "status": response.status_code, "duration_ms": duration_ms},
    )
    return response

_service: MarketService | None = None


def service() -> MarketService:
    global _service
    if _service is None:
        _service = MarketService()
    return _service


def _run(name: str, args: dict) -> dict:
    try:
        return call_tool(name, args, service())
    except ToolError as exc:
        status = (
            404
            if exc.code in {"unknown_instrument", "no_data"}
            else 503
            if exc.code == "live_unavailable"
            else 400
        )
        raise HTTPException(status_code=status, detail={"code": exc.code, "message": exc.message}) from exc


@app.get("/api/v1/health")
def health() -> dict:
    return {
        "ok": True,
        "provider": settings().provider,
        "live_provider": settings().live_provider,
        "sentiment_scorer": settings().sentiment_scorer,
        "auth_required": bool(settings().api_key),
        "rate_limit_per_minute": settings().rate_limit_per_minute,
        "version": app.version,
    }


@app.get("/api/v1/tools")
def tools() -> dict:
    return {"ok": True, "data": mcp_tool_list()}


@app.get("/api/v1/instruments")
def instruments(q: str = Query("", description="symbol prefix or name fragment"), limit: int = 20) -> dict:
    return _run("search_instruments", {"query": q, "limit": limit})


@app.get("/api/v1/instruments/{symbol}")
def instrument(symbol: str) -> dict:
    return _run("get_instrument", {"symbol": symbol})


@app.get("/api/v1/market/bars")
def bars(
    symbol: str,
    start: str | None = None,
    end: str | None = None,
    adjust: str = "raw",
    as_of: str | None = None,
) -> dict:
    return _run(
        "get_prices",
        {"symbol": symbol, "start": start, "end": end, "adjust": adjust, "as_of": as_of},
    )


class BacktestRequest(BaseModel):
    symbol: str
    strategy: dict | str | None = None
    start: str | None = None
    end: str | None = None
    cost_bps: float = 10.0
    slippage_bps: float = 5.0
    walk_forward: bool = False
    param_grid: list[dict] | None = None


@app.post("/api/v1/backtests")
def backtest(body: BacktestRequest) -> dict:
    return _run("run_backtest", body.model_dump())


class PortfolioRequest(BaseModel):
    holdings: str = Field(min_length=5, description="CSV text: symbol,quantity,avg_cost")
    as_of: str | None = None
    benchmark: str | None = None
    cash: float | None = None


@app.post("/api/v1/portfolios/risk")
def portfolio_risk(body: PortfolioRequest) -> dict:
    return _run("get_portfolio_risk", body.model_dump())


@app.get("/api/v1/regime-comparison/{symbol}")
def regime_compare(symbol: str, n_states: int = Query(default=4, ge=2, le=6)) -> dict:
    """HMM vs GMM on the same features. Declared separately from /regimes so the
    literal 'compare' cannot be parsed as a ticker."""
    from backend.evidence.envelope import Evidence, Provenance, envelope, utcnow
    from backend.regime.service import RegimeService

    svc = RegimeService(service())
    evidence = Evidence.mint(
        kind="regime_comparison",
        data=svc.compare_models(symbol, n_states=n_states),
        provenance=Provenance(
            source="regime:compare-v1",
            as_of=utcnow(),
            limitations=[
                "GMM has no transition matrix; it cannot express persistence",
                "state ids are not comparable across model families",
            ],
        ),
        key=f"regcmp:{symbol.upper()}:{n_states}",
    )
    return envelope(evidence)


@app.get("/api/v1/fundamentals/{symbol}/brief")
def fundamental_brief(symbol: str, as_of: str | None = None) -> dict:
    return _run("get_fundamental_brief", {"symbol": symbol, "as_of": as_of})


@app.get("/api/v1/fundamentals/{symbol}/brief/pdf")
def fundamental_brief_pdf(symbol: str, as_of: str | None = None) -> Response:
    """Download the same cited brief as a PDF. No LLM prose is added."""
    from backend.research.pdf import memo_to_pdf

    payload = _run("get_fundamental_brief", {"symbol": symbol, "as_of": as_of})
    pdf = memo_to_pdf(payload["data"]["markdown"])
    filename = f"skeaberg-{symbol.upper()}-brief-{as_of or 'latest'}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/v1/fundamentals/{symbol}")
def fundamentals(symbol: str, as_of: str | None = None) -> dict:
    return _run("get_fundamentals", {"symbol": symbol, "as_of": as_of})


@app.get("/api/v1/research/memo/{symbol}")
def memo(symbol: str, as_of: str | None = None) -> dict:
    return _run("get_research_memo", {"symbol": symbol, "as_of": as_of})


@app.get("/api/v1/research/memo/{symbol}/pdf")
def memo_pdf(symbol: str, as_of: str | None = None) -> Response:
    """Download the same cited memo as a PDF. No LLM prose is added."""
    from backend.research.pdf import memo_to_pdf

    payload = _run("get_research_memo", {"symbol": symbol, "as_of": as_of})
    pdf = memo_to_pdf(payload["data"]["markdown"])
    filename = f"skeaberg-{symbol.upper()}-{as_of or 'latest'}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class NewsIngestRequest(BaseModel):
    url: str | None = None
    publisher: str = "manual"
    sample: bool = False


@app.get("/api/v1/news")
def news(symbol: str | None = None, start: str | None = None, end: str | None = None) -> dict:
    from backend.sentiment.service import NewsService

    if symbol:
        return _run("get_news", {"symbol": symbol, "start": start, "end": end})
    service_ = NewsService()
    return {
        "ok": True,
        "data": [a.to_dict() for a in service_.articles(start=start and date.fromisoformat(start))[:100]],
    }


@app.get("/api/v1/sentiment/{symbol}")
def sentiment(symbol: str, start: str | None = None, end: str | None = None) -> dict:
    return _run("get_news_sentiment", {"symbol": symbol, "start": start, "end": end})


@app.post("/api/v1/news/ingest")
def news_ingest(body: NewsIngestRequest) -> dict:
    from backend.sentiment.service import NewsService

    service_ = NewsService()
    if body.sample or not body.url:
        return {"ok": True, "data": {**service_.ingest_sample(), "source": "sample"}}
    try:
        result = service_.ingest_url(body.url, body.publisher)
    except Exception as exc:  # noqa: BLE001 - surface the reason, do not hide it
        raise HTTPException(
            status_code=502, detail={"code": "ingest_failed", "message": str(exc)}
        ) from exc
    return {"ok": True, "data": {**result, "source": body.url}}


@app.get("/api/v1/regimes/{symbol}")
def regime(symbol: str, as_of: str | None = None) -> dict:
    return _run("get_regime", {"symbol": symbol, "as_of": as_of})


class RegimeRunRequest(BaseModel):
    symbol: str
    start: str
    end: str
    n_states: int = Field(default=4, ge=2, le=6, description="2-6 states; more is rarely better")


@app.post("/api/v1/regimes/runs")
def regime_run(body: RegimeRunRequest) -> dict:
    """Fit and persist a regime model. Fitting is explicit, never implicit."""
    from datetime import date as _date

    from backend.regime.service import RegimeService

    service_ = RegimeService(service())
    model = service_.fit(
        body.symbol, _date.fromisoformat(body.start), _date.fromisoformat(body.end), n_states=body.n_states
    )
    return {
        "ok": True,
        "data": {
            "model_id": model.model_id,
            "symbol": model.symbol,
            "n_states": model.n_states,
            "training_window": {"start": model.training_start, "end": model.training_end},
            "observations": model.n_observations,
        },
    }


@app.get("/api/v1/market/quality/{symbol}")
def quality(symbol: str, start: str | None = None, end: str | None = None) -> dict:
    return _run("get_data_quality", {"symbol": symbol, "start": start, "end": end})


@app.get("/api/v1/market/quote/{symbol}")
def quote(symbol: str, as_of: str | None = None) -> dict:
    return _run("get_quote", {"symbol": symbol, "as_of": as_of})


@app.get("/api/v1/market/live/{symbol}")
def live_quote(symbol: str) -> dict:
    return _run("get_live_quote", {"symbol": symbol})


@app.get("/api/v1/market/quotes")
def quotes(symbols: str = Query(..., description="comma-separated symbols")) -> dict:
    return _run("get_quotes", {"symbols": symbols})


@app.get("/api/v1/market/intraday")
def intraday(
    symbol: str,
    period: str = Query(default="1d", pattern="^(1d|5d|1mo|3mo)$"),
    interval: str = Query(default="1m", pattern="^(1m|2m|5m|15m|30m|60m|90m|1h)$"),
) -> dict:
    return _run("get_intraday", {"symbol": symbol, "period": period, "interval": interval})


class Query(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@app.post("/api/v1/assistant/query")
def assistant(body: Query) -> dict:
    """Grounded Q&A. Returns structured claims plus the citation audit, never raw prose."""
    from backend.agent.answer import answer_question
    from backend.agent.claims import check

    result = answer_question(body.question, service())
    report = check(result.answer, result.evidence)
    return {
        "ok": True,
        "data": {
            "answer": result.answer.render(),
            "refused": result.answer.refused,
            "refusal_reason": result.answer.refusal_reason,
            "claims": [c.model_dump() for c in result.answer.claims],
            "tool_calls": result.tool_calls,
            "citation_report": report.model_dump(),
            "evidence": [e.model_dump(mode="json") for e in result.evidence],
        },
    }


@app.get("/api/v1/market/coverage/{symbol}")
def coverage(symbol: str) -> dict:
    return {"ok": True, "data": service().coverage(symbol)}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.api.main:app",
        host=settings().api_host,
        port=settings().api_port,
        reload=True,
    )
