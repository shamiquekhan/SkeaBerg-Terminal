"""Test environment.

The repository's .env may point at the live NSE provider so the terminal shows
real prices. Tests must never depend on the network or on whatever happens to be
cached, so pin the deterministic provider before any test module imports the
settings object.
"""

import os
import shutil
import tempfile
from pathlib import Path

import pytest

os.environ["SKEABERG_PROVIDER"] = "synthetic"
# Tests must be deterministic and offline: never load FinBERT weights or call a
# live provider just because the developer's .env enables them.
os.environ["SKEABERG_SENTIMENT_SCORER"] = "lexicon"
os.environ["SKEABERG_LIVE_PROVIDER"] = "none"
# Tests must not write into the terminal's real bar store or model directory:
# synthetic bars mixed into a real series would corrupt the prices on screen.
os.environ["SKEABERG_DATA_DIR"] = tempfile.mkdtemp(prefix="skeaberg-tests-")


@pytest.fixture(scope="session", autouse=True)
def _copy_fundamentals_fixture():
    """Use the committed, static fundamentals dataset as a test fixture.

    It is copied into the isolated test data directory, never read from the
    developer's mutable ``data/`` tree by the service under test.
    """
    source = Path(__file__).resolve().parents[2] / "data" / "fundamentals"
    target = Path(os.environ["SKEABERG_DATA_DIR"]) / "fundamentals"
    if source.exists():
        shutil.copytree(source, target, dirs_exist_ok=True)
    yield
