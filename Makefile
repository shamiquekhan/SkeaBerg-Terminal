.PHONY: install test lint eval check api web streamlit data quality regime news demo actions backup finbert rescore cert mcp-config fundamentals

install:
	python3 -m venv .venv
	.venv/bin/pip install -e ".[dev]"

test:
	.venv/bin/pytest

lint:
	.venv/bin/ruff check backend scripts

eval:
	.venv/bin/python -m backend.agent.eval.runner

# The merge gate. Offline, deterministic and identical to CI: lint the code,
# run the tests against the synthetic provider, then the groundedness eval.
check: lint test eval

YEARS ?= 2

data:
	.venv/bin/python -m scripts.bootstrap_data --years $(YEARS)

# Refresh the committed Infosys dataset from SEC EDGAR. Requires a descriptive
# contact in SKEABERG_SEC_USER_AGENT, as SEC requires for automated access.
fundamentals:
	.venv/bin/python -m scripts.ingest_fundamentals_sec

quality:
	.venv/bin/python -m scripts.quality_report

regime:
	.venv/bin/python -m scripts.fit_regime

news:
	.venv/bin/python -m scripts.ingest_news

finbert:
	.venv/bin/python -m scripts.fetch_finbert

rescore:
	.venv/bin/python -m scripts.rescore_news

actions:
	.venv/bin/python -m scripts.ingest_corporate_actions --years 3 --write

backup:
	.venv/bin/python -m scripts.backup --create

demo: data actions news regime
	@echo "demo data ready"

API_PORT ?= 8000
WEB_PORT ?= 3000
API_HOST ?= 127.0.0.1
API_SSL_CERTFILE ?=
API_SSL_KEYFILE ?=
API_KEY ?= $(shell grep -s '^SKEABERG_API_KEY=' .env | cut -d= -f2- || true)
SSL_FLAGS = $(if $(API_SSL_CERTFILE),--ssl-certfile $(API_SSL_CERTFILE) --ssl-keyfile $(API_SSL_KEYFILE),)

api:
	.venv/bin/uvicorn backend.api.main:app --reload --host $(API_HOST) --port $(API_PORT) $(SSL_FLAGS)

cert:
	sh scripts/gen_dev_cert.sh

web:
	cd apps/web && SKEABERG_API_URL=http://127.0.0.1:$(API_PORT) SKEABERG_API_KEY=$(API_KEY) npm run dev -- -p $(WEB_PORT)

STREAMLIT_PORT ?= 8501
STREAMLIT_WATCHER ?= none
streamlit:
	.venv/bin/streamlit run streamlit_app.py --server.port $(STREAMLIT_PORT) --server.fileWatcherType $(STREAMLIT_WATCHER)

# Ports 8000/3000 are commonly taken by other local apps:
#   make api API_PORT=8011  &  make web API_PORT=8011 WEB_PORT=3010

mcp-config:
	.venv/bin/python -m backend.mcp_server --print-config
