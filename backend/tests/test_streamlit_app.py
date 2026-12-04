from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from backend.core.config import settings

APP = Path(__file__).resolve().parents[2] / "streamlit_app.py"
FUNDAMENTALS = Path(__file__).resolve().parents[2] / "data" / "fundamentals"
ALL_VIEWS = (
    "markets",
    "snapshot",
    "research",
    "regime",
    "news",
    "portfolio",
    "backtest",
    "memo",
)


def _fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("SKEABERG_DATA_DIR", str(tmp_path))
    if FUNDAMENTALS.exists():
        shutil.copytree(FUNDAMENTALS, tmp_path / "fundamentals", dirs_exist_ok=True)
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


@pytest.mark.parametrize("view", ALL_VIEWS)
def test_streamlit_every_view_renders(monkeypatch, tmp_path, view):
    _fresh(monkeypatch, tmp_path)
    app = AppTest.from_file(str(APP), default_timeout=90)
    app.query_params["view"] = view
    if view == "research":
        app.query_params["symbol"] = "INFY"
    app.run()
    assert not app.exception


def test_streamlit_research_view_renders_cited_brief(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    app = AppTest.from_file(str(APP), default_timeout=90)
    app.query_params["view"] = "research"
    app.query_params["symbol"] = "INFY"
    app.run()
    assert not app.exception
    assert any("INFY research brief" in block.value for block in app.markdown)
    assert any("Infosys" in block.value for block in app.markdown)
    assert any("Four-quarter trend" in block.value for block in app.markdown)
    assert any("not investment advice" in block.value for block in app.markdown)
