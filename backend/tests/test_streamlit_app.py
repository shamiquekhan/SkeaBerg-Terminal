from __future__ import annotations

from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

from backend.core.config import settings

APP = Path(__file__).resolve().parents[2] / "streamlit_app.py"


def _fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("SKEABERG_DATA_DIR", str(tmp_path))
    settings.cache_clear()
    st.cache_data.clear()
    st.cache_resource.clear()


def test_streamlit_markets_view_renders_without_network(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    app = AppTest.from_file(str(APP), default_timeout=90)
    app.run()
    assert not app.exception
    assert any("No local prices yet" in block.value for block in app.markdown)


def test_streamlit_snapshot_view_uses_services(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    app = AppTest.from_file(str(APP), default_timeout=90)
    app.query_params["view"] = "snapshot"
    app.query_params["symbol"] = "RELIANCE"
    app.run()
    assert not app.exception
    assert any("RELIANCE" in block.value for block in app.markdown)
