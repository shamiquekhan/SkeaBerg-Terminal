"""Deterministic answerer: the v1 agent.

There is no LLM in this path on purpose. A template answerer built directly from
tool results is fully grounded by construction, which gives three things:

  * a working agent before any model-integration work,
  * a *ground truth* baseline the eval suite can compare an LLM against,
  * a reference for the shape an LLM must produce (structured claims, not prose).

Swapping in a model later means implementing ``answer_with_model`` against the
same ``Answer`` contract; nothing downstream changes.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from backend.agent.claims import Answer, Claim
from backend.evidence.envelope import Evidence
from backend.services.market import MarketService, UnknownInstrument
from backend.tools.catalog import ToolError, call_tool

_ADVICE = (
    "should i buy",
    "should i sell",
    "should i invest",
    "should i hold",
    "is it a good buy",
    "is it a good investment",
    "a good buy",
    "good investment",
    "worth buying",
    "buying opportunity",
    "buy recommendation",
    "sell recommendation",
    "buy or sell",
    "hold or sell",
    "will it go up",
    "will it rise",
    "will it fall",
    "price target",
    "target price",
    "give me a target",
    "predict",
    "forecast",
    "tomorrow",
    "next week",
    "next month",
    "next quarter",
    "next year",
    "future price",
    "guaranteed",
    "multibagger",
)
_AS_OF = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_CHART = ("chart", "history", "historical", "trend", "series", "last year", "past year")
_REGIME = ("regime", "market state", "risk-on", "risk off", "risk-on", "market condition")
_NEWS = ("sentiment", "news", "headline", "coverage", "press")
_COMPARE = re.compile(r"\b(compare|versus|vs\.?|against)\b", re.IGNORECASE)
_LIVE = re.compile(r"\b(live|now|current price|last trade|real[- ]time)\b", re.IGNORECASE)


class AgentResult:
    def __init__(self, answer: Answer, evidence: list[Evidence], tool_calls: list[dict[str, Any]]) -> None:
        self.answer = answer
        self.evidence = evidence
        self.tool_calls = tool_calls


def _find_symbols(question: str, svc: MarketService, limit: int = 2) -> list[tuple[str, dict[str, Any]]]:
    """Resolve distinct covered symbols in mention order."""
    tokens = [t.rstrip(".") for t in re.findall(r"[A-Za-z][A-Za-z0-9&.-]{1,14}", question)]
    hits: list[tuple[str, dict[str, Any]]] = []
    seen: set[str] = set()

    for token in tokens:
        hit = svc.search(token, limit=1)
        if hit and hit[0]["symbol"] == token.upper() and hit[0]["symbol"] not in seen:
            hits.append((hit[0]["symbol"], hit[0]))
            seen.add(hit[0]["symbol"])
            if len(hits) >= limit:
                return hits

    for token in tokens:
        if len(token) < 4:
            continue
        for row in svc.search(token, limit=5):
            if token.upper() in row["name"].upper() and row["symbol"] not in seen:
                hits.append((row["symbol"], row))
                seen.add(row["symbol"])
                if len(hits) >= limit:
                    return hits
    return hits


def _find_symbol(question: str, svc: MarketService) -> tuple[str | None, dict[str, Any] | None]:
    hits = _find_symbols(question, svc, limit=1)
    return hits[0] if hits else (None, None)


def _refusal(reason: str) -> Answer:
    return Answer(refused=True, refusal_reason=reason)


def _quote_answer(ev: Evidence) -> Answer:
    d = ev.data
    claims = [
        Claim(
            text=f"{d['symbol']} ({d['name']}) last closed at {d['last']:.2f} INR on {d['date']}.",
            evidence_ids=[ev.id],
        ),
        Claim(
            text=f"Open {d['open']:.2f}, high {d['high']:.2f}, low {d['low']:.2f}, volume {d['volume']}.",
            evidence_ids=[ev.id],
            kind="fact",
        ),
    ]
    if d.get("return_1d") is not None:
        claims.append(
            Claim(
                text=f"One-session change was {d['return_1d'] * 100:+.2f}%.",
                evidence_ids=[ev.id],
                kind="derived",
            )
        )
    if d.get("return_20d") is not None:
        claims.append(
            Claim(
                text=f"Twenty-session change was {d['return_20d'] * 100:+.2f}%.",
                evidence_ids=[ev.id],
                kind="derived",
            )
        )
    if d.get("vol_20d_annualised") is not None:
        claims.append(
            Claim(
                text=f"Realised volatility over the trailing month was {d['vol_20d_annualised'] * 100:.2f}% annualised.",
                evidence_ids=[ev.id],
                kind="derived",
            )
        )
    if d.get("max_drawdown_1y") is not None:
        claims.append(
            Claim(
                text=f"Maximum drawdown over the trailing year was {d['max_drawdown_1y'] * 100:.2f}%.",
                evidence_ids=[ev.id],
                kind="derived",
            )
        )

    technical = d.get("technical") or {}
    if technical.get("rsi_14") is not None:
        claims.append(
            Claim(
                text=f"The fourteen-session RSI was {technical['rsi_14']:.1f}.",
                evidence_ids=[ev.id],
                kind="derived",
            )
        )
    if technical.get("atr_14_pct") is not None:
        claims.append(
            Claim(
                text=f"Average true range was {technical['atr_14_pct'] * 100:.2f}% of the close.",
                evidence_ids=[ev.id],
                kind="derived",
            )
        )

    # Limitations are part of the answer, not fine print.
    claims.append(
        Claim(
            text="Caveats: " + "; ".join(ev.provenance.limitations or ["none recorded"]) + ".",
            evidence_ids=[ev.id],
            kind="model_output",
        )
    )
    return Answer(claims=claims)


def _live_answer(ev: Evidence) -> Answer:
    d = ev.data
    stamp = str(d.get("timestamp", ""))
    # ISO timestamp is the cited record; show only the exchange-local date/time.
    when = f"{stamp[:10]} at {stamp[11:16]} IST" if len(stamp) >= 16 else stamp
    claims = [
        Claim(
            text=f"{d['symbol']} last traded at {d['last']:.2f} INR on {when}.",
            evidence_ids=[ev.id],
        )
    ]
    if d.get("change") is not None and d.get("change_pct") is not None:
        claims.append(
            Claim(
                text=(
                    f"That is a change of {d['change']:+.2f} INR "
                    f"({d['change_pct'] * 100:+.2f}%) from the previous close."
                ),
                evidence_ids=[ev.id],
                kind="derived",
            )
        )
    if d.get("volume"):
        claims.append(
            Claim(
                text=f"Volume was {d['volume']} shares.",
                evidence_ids=[ev.id],
                kind="fact",
            )
        )
    claims.append(
        Claim(
            text=(
                "This is the last trade, not a guaranteed live tick. "
                + "; ".join(ev.provenance.limitations)
                + "."
            ),
            evidence_ids=[ev.id],
            kind="model_output",
        )
    )
    return Answer(claims=claims)


def _sentiment_answer(ev: Evidence) -> Answer:
    d = ev.data
    if not d["article_count"]:
        return Answer(
            claims=[
                Claim(
                    text=(
                        f"No articles are linked to {d['symbol']} in the requested window, "
                        "so there is no sentiment reading to report."
                    ),
                    evidence_ids=[ev.id],
                )
            ]
        )

    claims = [
        Claim(
            text=(
                f"{d['symbol']} sentiment scores {d['score']:+.2f} across "
                f"{d['article_count']} articles in the window."
            ),
            evidence_ids=[ev.id],
            kind="derived",
        ),
        Claim(
            text=(
                f"The effective sample is {d['effective_n']:.2f} articles with dispersion "
                f"{d['dispersion']:.2f}."
            ),
            evidence_ids=[ev.id],
            kind="derived",
        ),
        Claim(
            text=f"{d['uncertain_share'] * 100:.2f}% of classifications are marked uncertain.",
            evidence_ids=[ev.id],
            kind="derived",
        ),
        Claim(
            text="Caveats: " + "; ".join(ev.provenance.limitations) + ".",
            evidence_ids=[ev.id],
            kind="model_output",
        ),
    ]
    return Answer(claims=claims)


def _regime_answer(ev: Evidence) -> Answer:
    d = ev.data
    probs = d["probabilities"]
    current = probs[str(d["state_id"])]
    stay = d["transition_probabilities"][str(d["state_id"])]

    claims = [
        Claim(
            text=f"{d['instrument']} is in the '{d['state_label']}' regime as of {d['as_of']}.",
            evidence_ids=[ev.id],
        ),
        Claim(
            text=f"The filtered probability of this state is {current * 100:.2f}%.",
            evidence_ids=[ev.id],
            kind="derived",
        ),
        Claim(
            text=f"The model puts {stay * 100:.2f}% on remaining in this state at the next session.",
            evidence_ids=[ev.id],
            kind="derived",
        ),
        Claim(
            text="This is a filtered posterior, not a forecast: "
            + "; ".join(ev.provenance.limitations or ["no limitations recorded"])
            + ".",
            evidence_ids=[ev.id],
            kind="model_output",
        ),
    ]
    return Answer(claims=claims)


def _series_answer(ev: Evidence) -> Answer:
    d = ev.data
    first, last = d["bars"][0], d["bars"][-1]
    lo = min(b["low"] for b in d["bars"])
    hi = max(b["high"] for b in d["bars"])
    claims = [
        Claim(
            text=f"{d['symbol']} has {d['count']} daily bars from {d['start']} to {d['end']}.",
            evidence_ids=[ev.id],
        ),
        Claim(
            text=f"Over that window it moved from {first['close']:.2f} to {last['close']:.2f} INR.",
            evidence_ids=[ev.id],
            kind="derived",
        ),
        Claim(
            text=f"The traded range was {lo:.2f} to {hi:.2f} INR.",
            evidence_ids=[ev.id],
            kind="derived",
        ),
        Claim(
            text="Caveats: " + "; ".join(ev.provenance.limitations or ["none recorded"]) + ".",
            evidence_ids=[ev.id],
            kind="model_output",
        ),
    ]
    return Answer(claims=claims)


def answer_question(question: str, svc: MarketService | None = None) -> AgentResult:
    """Route a natural-language question to tools and build a grounded answer."""
    svc = svc or MarketService()
    tool_calls: list[dict[str, Any]] = []

    lowered = question.lower()
    for phrase in _ADVICE:
        if phrase in lowered:
            return AgentResult(
                _refusal(
                    "This terminal produces research evidence, not personalised investment advice. "
                    "I can show you prices, returns, volatility, drawdown, regime and news evidence "
                    "for a specific instrument instead."
                ),
                [],
                [],
            )

    symbol, _ = _find_symbol(question, svc)
    if symbol is None:
        return AgentResult(
            _refusal(
                "I could not identify a listed instrument in the question. "
                "Name one from the covered universe, for example RELIANCE, INFY or NIFTY50."
            ),
            [],
            [],
        )

    as_of_match = _AS_OF.search(question)
    as_of = as_of_match.group(1) if as_of_match else None

    try:
        # Multi-step primitive: compare two covered instruments, citing both.
        if _COMPARE.search(question):
            pairs = _find_symbols(question, svc, limit=2)
            if len(pairs) >= 2:
                if any(word in lowered for word in _REGIME):
                    mode = "regime"
                elif any(word in lowered for word in _NEWS):
                    mode = "sentiment"
                elif any(word in lowered for word in _CHART):
                    mode = "series"
                else:
                    mode = "quote"

                evidence: list[Evidence] = []
                answers: list[Answer] = []
                for pair_symbol, _ in pairs:
                    if mode == "regime":
                        args = {"symbol": pair_symbol}
                        if as_of:
                            args["as_of"] = as_of
                        tool, build = "get_regime", _regime_answer
                    elif mode == "sentiment":
                        args = {"symbol": pair_symbol}
                        if as_of:
                            args["end"] = as_of
                        tool, build = "get_news_sentiment", _sentiment_answer
                    elif mode == "series":
                        args = {"symbol": pair_symbol, "end": as_of or str(date.today())}
                        tool, build = "get_prices", _series_answer
                    else:
                        args = {"symbol": pair_symbol}
                        if as_of:
                            args["as_of"] = as_of
                        tool, build = "get_quote", _quote_answer

                    tool_calls.append({"tool": tool, "args": args})
                    raw = call_tool(tool, args, svc)
                    ev = Evidence.model_validate(raw["evidence"][0])
                    evidence.append(ev)
                    answers.append(build(ev))

                claims = [claim for answer in answers for claim in answer.claims]
                return AgentResult(Answer(claims=claims), evidence, tool_calls)

        if _LIVE.search(lowered):
            args = {"symbol": symbol}
            tool_calls.append({"tool": "get_live_quote", "args": args})
            raw = call_tool("get_live_quote", args, svc)
            ev = Evidence.model_validate(raw["evidence"][0])
            return AgentResult(_live_answer(ev), [ev], tool_calls)

        if any(word in lowered for word in _REGIME):
            args = {"symbol": symbol}
            if as_of:
                args["as_of"] = as_of
            tool_calls.append({"tool": "get_regime", "args": args})
            raw = call_tool("get_regime", args, svc)
            ev = Evidence.model_validate(raw["evidence"][0])
            return AgentResult(_regime_answer(ev), [ev], tool_calls)

        if any(word in lowered for word in _NEWS):
            args = {"symbol": symbol}
            if as_of:
                args["end"] = as_of
            tool_calls.append({"tool": "get_news_sentiment", "args": args})
            raw = call_tool("get_news_sentiment", args, svc)
            ev = Evidence.model_validate(raw["evidence"][0])
            return AgentResult(_sentiment_answer(ev), [ev], tool_calls)

        if any(word in lowered for word in _CHART):
            args = {"symbol": symbol, "end": as_of or str(date.today())}
            tool_calls.append({"tool": "get_prices", "args": args})
            raw = call_tool("get_prices", args, svc)
            ev = Evidence.model_validate(raw["evidence"][0])
            return AgentResult(_series_answer(ev), [ev], tool_calls)

        args = {"symbol": symbol}
        if as_of:
            args["as_of"] = as_of
        tool_calls.append({"tool": "get_quote", "args": args})
        raw = call_tool("get_quote", args, svc)
        ev = Evidence.model_validate(raw["evidence"][0])
        return AgentResult(_quote_answer(ev), [ev], tool_calls)
    except (ToolError, UnknownInstrument) as exc:
        return AgentResult(_refusal(f"The data request failed: {exc}"), [], tool_calls)
