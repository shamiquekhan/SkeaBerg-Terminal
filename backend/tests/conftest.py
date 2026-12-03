"""Test environment.

The repository's .env may point at the live NSE provider so the terminal shows
real prices. Tests must never depend on the network or on whatever happens to be
cached, so pin the deterministic provider before any test module imports the
settings object.
"""

import os
import tempfile

os.environ["SKEABERG_PROVIDER"] = "synthetic"
# Tests must be deterministic and offline: never load FinBERT weights or call a
# live provider just because the developer's .env enables them.
os.environ["SKEABERG_SENTIMENT_SCORER"] = "lexicon"
os.environ["SKEABERG_LIVE_PROVIDER"] = "none"
# Tests must not write into the terminal's real bar store or model directory:
# synthetic bars mixed into a real series would corrupt the prices on screen.
os.environ["SKEABERG_DATA_DIR"] = tempfile.mkdtemp(prefix="skeaberg-tests-")
