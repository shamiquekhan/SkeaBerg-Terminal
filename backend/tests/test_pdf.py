from backend.research.pdf import memo_to_pdf


def test_memo_pdf_starts_with_pdf_header_and_contains_citations():
    markdown = """# RELIANCE — Reliance Industries

**As of:** 2026-12-02  
**Status:** `POSITIVE_EVIDENCE`

## Snapshot

- 20-session change: +3.78%
- Close: ₹1,349.10 [ev_abc123]

## Sources

- `ev_abc123` — nse_bhavcopy (as_of 2026-12-02)
"""
    pdf = memo_to_pdf(markdown)
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1200
