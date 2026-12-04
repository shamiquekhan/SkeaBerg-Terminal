# Streamlit deployment

This is the deployable Streamlit app. It imports the same services as the API and
Next.js shell, so there is still one implementation of every market fact.

## Run locally

```bash
make install
make demo          # optional: official NSE EOD history; local app uses it when present
.venv/bin/streamlit run streamlit_app.py --server.port 8501
```

If the machine has a low inotify watch limit (common in containers), add
`--server.fileWatcherType none`; `make streamlit` already does this by default.

Open http://localhost:8501.

On a fresh machine with no `data/processed/bars`, the app defaults to
`SKEABERG_PROVIDER=yfinance` and fetches history on demand. It never substitutes
synthetic prices.

## Streamlit Community Cloud

1. Push the repository to GitHub.
2. Create a new Streamlit app with `streamlit_app.py` as the entry point.
3. Set secrets:

```toml
# .streamlit/secrets.toml (not committed)
password = "a-long-random-string"
```

`requirements.txt` installs the package plus Streamlit.

The app writes its Yahoo history cache under `data/processed/bars_yfinance`
when the repository is writable; otherwise it uses `/tmp/skeaberg-data`.
The cache is ephemeral on Community Cloud, so the first visit may show the
"Load market history" empty state.

## Views

Markets, Snapshot, Research, Regime, News, Portfolio, Backtest, Memo.

The Market view reads the local store; on a fresh cloud app it offers one
explicit action to load history for the 53 instruments. No synthetic fallback.
Snapshot fetches one symbol on demand. Research renders the cited Infosys brief
from the same fundamentals service as the API and offers Markdown/PDF downloads;
if no dataset is present it shows an explicit empty state, not a placeholder
brief. News offers an explicit "Fetch configured feeds" action. Portfolio starts
from an editable sample holdings CSV; all prices are real.

On Streamlit Cloud the app copies `data/reference` and `data/fundamentals` into
its writable data directory. The fundamentals dataset is static and committed;
no SEC request is made while rendering a brief.

## FinBERT

FinBERT weights are not committed. Local checkouts with `make finbert` use the
pinned model; a cloud deployment without `torch`/`transformers` defaults to the
lexicon scorer and says so. To use FinBERT on Cloud, add the `.[finbert]` extra
to `requirements.txt`, install the weights at build time, and set
`SKEABERG_SENTIMENT_SCORER=finbert`.

## Security

- Optional password gate via `st.secrets["password"]`.
- No order-placement path.
- Live data remains labelled as an unofficial overlay.
- Rate limiting/auth are per-process in the API; Streamlit Cloud's password gate
  is the access control for the dashboard.

## Design

The app follows the Hallmark Console theme: graphite surfaces, Host Grotesk for
reading, Atkinson Hyperlegible Mono for measured values, amber for the one
primary action, cool blue for instrument readings. The CSS stamp, tokens, focus
states, reduced-motion fallback and app states live in `assets/skeaberg.css`.
