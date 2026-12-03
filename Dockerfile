FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md Makefile ./
COPY backend ./backend
COPY scripts ./scripts
COPY config ./config
COPY data/reference ./data/reference

RUN pip install .

ARG INSTALL_FINBERT=true
ARG PRELOAD_FINBERT=false
RUN if [ "$INSTALL_FINBERT" = "true" ]; then \
      pip install --index-url https://download.pytorch.org/whl/cpu 'torch>=2.2' \
      && pip install 'transformers>=4.40' 'huggingface_hub>=0.23' \
      && if [ "$PRELOAD_FINBERT" = "true" ]; then python -m scripts.fetch_finbert; fi; \
    fi

RUN mkdir -p /app/logs /app/data
EXPOSE 8000

# Set SKEABERG_BOOTSTRAP=true for the first run to populate NSE EOD history.
CMD ["sh", "scripts/start_api.sh"]
