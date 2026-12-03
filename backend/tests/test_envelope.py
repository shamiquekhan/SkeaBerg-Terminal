from datetime import UTC, datetime

import pytest

from backend.evidence.envelope import Evidence, Provenance, envelope


def prov(**kw):
    base = dict(
        source="test",
        as_of=datetime(2026, 12, 1, 18, 30, tzinfo=UTC),
    )
    base.update(kw)
    return Provenance(**base)


def test_ids_are_deterministic_for_the_same_fact():
    a = Evidence.mint(kind="quote", data={"close": 100.0}, provenance=prov(), key="quote:X:2026-12-01")
    b = Evidence.mint(kind="quote", data={"close": 100.0}, provenance=prov(), key="quote:X:2026-12-01")
    assert a.id == b.id
    assert a.id.startswith("ev_")


def test_different_facts_get_different_ids():
    a = Evidence.mint(kind="quote", data={"close": 100.0}, provenance=prov(), key="quote:X:2026-12-01")
    b = Evidence.mint(kind="quote", data={"close": 101.0}, provenance=prov(), key="quote:X:2026-12-02")
    assert a.id != b.id


def test_naive_timestamps_are_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        Provenance(source="test", as_of=datetime(2026, 12, 1))


def test_envelope_carries_ids_and_provenance():
    ev = Evidence.mint(kind="instrument", data={"symbol": "X"}, provenance=prov(), key="inst:X")
    payload = envelope(ev)
    assert payload["ok"] is True
    assert payload["evidence_ids"] == [ev.id]
    assert payload["evidence"][0]["provenance"]["source"] == "test"


def test_envelope_rejects_empty():
    with pytest.raises(ValueError):
        envelope([])
