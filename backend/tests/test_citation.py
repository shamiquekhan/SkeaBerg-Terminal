from datetime import UTC, datetime

from backend.agent.claims import Answer, Claim, check, extract_numbers
from backend.evidence.envelope import Evidence, Provenance

PROV = Provenance(source="test", as_of=datetime(2026, 12, 1, 18, 30, tzinfo=UTC))
QUOTE = Evidence.mint(
    kind="quote",
    data={"last": 1284.5, "return_1d": 0.004213, "vol": 0.184, "volume": 1234567},
    provenance=PROV,
    key="quote:RELIANCE:2026-12-01",
)


def test_grounded_answer_passes():
    answer = Answer(
        claims=[
            Claim(text="RELIANCE closed at 1284.50 on 2026-12-01.", evidence_ids=[QUOTE.id]),
            Claim(text="One-session change was +0.42%.", evidence_ids=[QUOTE.id], kind="derived"),
            Claim(text="Volatility was 18.40% annualised.", evidence_ids=[QUOTE.id], kind="derived"),
            Claim(text="Volume was 1234567.", evidence_ids=[QUOTE.id]),
        ]
    )
    report = check(answer, [QUOTE])
    assert report.ok, report.summary()
    assert report.resolved_ids == 4


def test_hallucinated_number_is_rejected():
    answer = Answer(
        claims=[
            Claim(text="RELIANCE closed at 1284.50.", evidence_ids=[QUOTE.id]),
            Claim(text="It will reach 2450.00 next month.", evidence_ids=[QUOTE.id], kind="derived"),
        ]
    )
    report = check(answer, [QUOTE])
    assert not report.ok
    assert any(f.reason == "untraceable_number" for f in report.failures)


def test_uncited_claim_is_rejected():
    answer = Answer(claims=[Claim(text="RELIANCE looks strong.")])
    report = check(answer, [QUOTE])
    assert not report.ok
    assert report.failures[0].reason == "uncited_claim"


def test_unknown_evidence_id_is_rejected():
    answer = Answer(claims=[Claim(text="RELIANCE closed at 1284.50.", evidence_ids=["ev_deadbeef"])])
    report = check(answer, [QUOTE])
    assert not report.ok
    assert report.failures[0].reason == "unknown_evidence_id"


def test_dates_and_horizons_are_not_treated_as_facts():
    answer = Answer(
        claims=[Claim(text="Over the last 1y, the 20d trend was positive on 2026-12-01.", evidence_ids=[QUOTE.id])]
    )
    assert check(answer, [QUOTE]).ok
    assert extract_numbers("Over 1y the 20d trend rose on 2026-12-01") == []


def test_refusal_without_claims_is_valid():
    report = check(Answer(refused=True, refusal_reason="no data"), [])
    assert report.ok


def test_empty_answer_is_not_grounded():
    assert not check(Answer(), []).ok
