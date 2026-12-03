"""Instrument universe.

A trading-symbol snapshot, not a point-in-time membership history. Index
membership changes; using today's list for a 10-year backtest is survivorship
bias (GUIDE_2 SS6.4). Every consumer of this module must label results
accordingly, which is why ``UNIVERSE_LIMITATION`` is exported and attached to
instrument evidence.
"""

from __future__ import annotations

from dataclasses import dataclass

UNIVERSE_LIMITATION = (
    "current-constituent universe snapshot; index membership is not point-in-time, "
    "so historical studies carry survivorship bias"
)

SNAPSHOT_DATE = "2026-12-01"


@dataclass(frozen=True)
class UniverseEntry:
    symbol: str
    name: str
    sector: str
    is_index: bool = False


# NIFTY 50 plus the four indices the MVP covers. Verify against the exchange
# constituent file at build time; symbols get renamed (e.g. ETERNAL).
_CONSTITUENTS: tuple[UniverseEntry, ...] = (
    UniverseEntry("RELIANCE", "Reliance Industries", "Energy"),
    UniverseEntry("TCS", "Tata Consultancy Services", "Information Technology"),
    UniverseEntry("HDFCBANK", "HDFC Bank", "Financial Services"),
    UniverseEntry("ICICIBANK", "ICICI Bank", "Financial Services"),
    UniverseEntry("INFY", "Infosys", "Information Technology"),
    UniverseEntry("BHARTIARTL", "Bharti Airtel", "Telecommunication"),
    UniverseEntry("ITC", "ITC", "Fast Moving Consumer Goods"),
    UniverseEntry("SBIN", "State Bank of India", "Financial Services"),
    UniverseEntry("LT", "Larsen & Toubro", "Construction"),
    UniverseEntry("KOTAKBANK", "Kotak Mahindra Bank", "Financial Services"),
    UniverseEntry("AXISBANK", "Axis Bank", "Financial Services"),
    UniverseEntry("HINDUNILVR", "Hindustan Unilever", "Fast Moving Consumer Goods"),
    UniverseEntry("BAJFINANCE", "Bajaj Finance", "Financial Services"),
    UniverseEntry("MARUTI", "Maruti Suzuki India", "Automobile"),
    UniverseEntry("ASIANPAINT", "Asian Paints", "Consumer Durables"),
    UniverseEntry("HCLTECH", "HCL Technologies", "Information Technology"),
    UniverseEntry("SUNPHARMA", "Sun Pharmaceutical Industries", "Healthcare"),
    UniverseEntry("TITAN", "Titan Company", "Consumer Durables"),
    UniverseEntry("ULTRACEMCO", "UltraTech Cement", "Construction Materials"),
    UniverseEntry("WIPRO", "Wipro", "Information Technology"),
    UniverseEntry("NESTLEIND", "Nestle India", "Fast Moving Consumer Goods"),
    # Tata Motors demerged in Oct 2025; the passenger-vehicle listing trades as TMPV.
    UniverseEntry("TMPV", "Tata Motors Passenger Vehicles", "Automobile"),
    UniverseEntry("POWERGRID", "Power Grid Corporation of India", "Power"),
    UniverseEntry("NTPC", "NTPC", "Power"),
    UniverseEntry("TATASTEEL", "Tata Steel", "Metals & Mining"),
    UniverseEntry("ADANIENT", "Adani Enterprises", "Metals & Mining"),
    UniverseEntry("ADANIPORTS", "Adani Ports and SEZ", "Services"),
    UniverseEntry("JSWSTEEL", "JSW Steel", "Metals & Mining"),
    UniverseEntry("ONGC", "Oil & Natural Gas Corporation", "Energy"),
    UniverseEntry("COALINDIA", "Coal India", "Energy"),
    UniverseEntry("GRASIM", "Grasim Industries", "Construction Materials"),
    UniverseEntry("TECHM", "Tech Mahindra", "Information Technology"),
    UniverseEntry("HINDALCO", "Hindalco Industries", "Metals & Mining"),
    UniverseEntry("DRREDDY", "Dr. Reddy's Laboratories", "Healthcare"),
    UniverseEntry("CIPLA", "Cipla", "Healthcare"),
    UniverseEntry("DIVISLAB", "Divi's Laboratories", "Healthcare"),
    UniverseEntry("EICHERMOT", "Eicher Motors", "Automobile"),
    UniverseEntry("BAJAJFINSV", "Bajaj Finserv", "Financial Services"),
    UniverseEntry("BRITANNIA", "Britannia Industries", "Fast Moving Consumer Goods"),
    UniverseEntry("HEROMOTOCO", "Hero MotoCorp", "Automobile"),
    UniverseEntry("INDUSINDBK", "IndusInd Bank", "Financial Services"),
    UniverseEntry("APOLLOHOSP", "Apollo Hospitals Enterprise", "Healthcare"),
    UniverseEntry("TATACONSUM", "Tata Consumer Products", "Fast Moving Consumer Goods"),
    UniverseEntry("SBILIFE", "SBI Life Insurance", "Financial Services"),
    UniverseEntry("HDFCLIFE", "HDFC Life Insurance", "Financial Services"),
    UniverseEntry("BPCL", "Bharat Petroleum", "Energy"),
    UniverseEntry("ETERNAL", "Eternal (formerly Zomato)", "Consumer Services"),
    UniverseEntry("TRENT", "Trent", "Consumer Services"),
    UniverseEntry("BEL", "Bharat Electronics", "Capital Goods"),
    UniverseEntry("SHRIRAMFIN", "Shriram Finance", "Financial Services"),
)

_INDICES: tuple[UniverseEntry, ...] = (
    UniverseEntry("NIFTY50", "NIFTY 50", "Index", is_index=True),
    UniverseEntry("NIFTYBANK", "NIFTY Bank", "Index", is_index=True),
    UniverseEntry("NIFTYIT", "NIFTY IT", "Index", is_index=True),
    UniverseEntry("SENSEX", "BSE SENSEX", "Index", is_index=True),
)

UNIVERSE: tuple[UniverseEntry, ...] = _CONSTITUENTS + _INDICES

BY_SYMBOL: dict[str, UniverseEntry] = {e.symbol: e for e in UNIVERSE}


def get(symbol: str) -> UniverseEntry | None:
    return BY_SYMBOL.get(symbol.strip().upper())


def search(query: str, limit: int = 20) -> list[UniverseEntry]:
    """Symbol prefix match first, then name/sector substring. Deterministic order."""
    q = query.strip().upper()
    if not q:
        return list(UNIVERSE)[:limit]
    prefix = [e for e in UNIVERSE if e.symbol.startswith(q)]
    rest = [
        e
        for e in UNIVERSE
        if e not in prefix and (q in e.symbol or q in e.name.upper() or q in e.sector.upper())
    ]
    return (prefix + rest)[:limit]
