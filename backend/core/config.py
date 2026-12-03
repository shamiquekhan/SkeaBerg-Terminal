"""Runtime configuration. All paths resolve under the repo root by default."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="SKEABERG_", extra="ignore")

    # Data
    data_dir: Path = REPO_ROOT / "data"
    provider: str = "nse_bhavcopy"  # "nse_bhavcopy" | "yfinance" | "synthetic" (tests)
    universe_size: int = 50

    # Live overlay (real-time/last-trade quotes). Never falls back to synthetic.
    live_provider: str = "yfinance"  # "yfinance" | "indian_stock_api" | "none"
    live_api_url: str = ""
    live_refresh_seconds: int = 30
    live_stale_seconds: int = 900

    # Server
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_key: str = ""  # when set, all /api/v1 routes except health require it
    rate_limit_per_minute: int = 240  # 0 disables the in-process limiter

    # Structured audit logs
    log_level: str = "INFO"
    log_file: str = ""
    log_json: bool = True

    # News sentiment. `lexicon` is the offline baseline; `finbert` requires the
    # optional `.[finbert]` extra (torch + transformers) and cached weights.
    sentiment_scorer: str = "lexicon"  # "lexicon" | "finbert"
    finbert_model: str = "ProsusAI/finbert"
    finbert_revision: str = "0bc2ac10dda6929bcb1f77ccc43c7ec5c424f031"

    # Agent. Model choice is configuration, never hardcoded.
    agent_model: str = "deterministic-v1"
    agent_max_tool_calls: int = 12
    agent_max_tokens: int = 12000

    @property
    def bars_dir(self) -> Path:
        return self.data_dir / "processed" / "bars"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"


@lru_cache
def settings() -> Settings:
    return Settings()
