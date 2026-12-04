"""Guard the test suite against writing into the checkout's real data tree.

The tests use a synthetic provider and a temporary data directory. If that pin
regresses, a test run can mix synthetic bars into the developer's real store or
overwrite a committed fundamentals dataset. This is cheap to assert and easy to
forget.
"""

from __future__ import annotations

import os
from pathlib import Path

from backend.core.config import REPO_ROOT, Settings


def test_data_dir_is_isolated_from_the_checkout() -> None:
    data_dir = Path(os.environ["SKEABERG_DATA_DIR"]).resolve()
    repo_data = (REPO_ROOT / "data").resolve()
    fresh = Settings()

    assert data_dir != repo_data
    assert repo_data not in data_dir.parents
    assert "skeaberg-tests-" in str(data_dir)
    assert fresh.data_dir.resolve() == data_dir
    assert fresh.provider == "synthetic"
    assert fresh.live_provider == "none"
    assert fresh.sentiment_scorer == "lexicon"


def test_fundamentals_fixture_was_copied() -> None:
    fixture = Path(os.environ["SKEABERG_DATA_DIR"]) / "fundamentals" / "INFY.json"
    assert fixture.exists(), "the fundamentals fixture must be copied into the temp data dir"
    assert fixture != REPO_ROOT / "data" / "fundamentals" / "INFY.json"
