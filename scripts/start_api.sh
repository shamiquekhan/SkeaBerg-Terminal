#!/bin/sh
set -eu

# First run: populate the official EOD history and corporate actions.
if [ "${SKEABERG_BOOTSTRAP:-false}" = "true" ]; then
  python -m scripts.bootstrap_data --years "${SKEABERG_BOOTSTRAP_YEARS:-2}" || true
  python -m scripts.ingest_corporate_actions --years 3 --write || true
fi

exec uvicorn backend.api.main:app \
  --host "${SKEABERG_API_HOST:-0.0.0.0}" \
  --port "${SKEABERG_API_PORT:-8000}"
