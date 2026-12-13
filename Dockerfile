FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /bin/uv

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

RUN groupadd --gid 1000 booktracker \
    && useradd --uid 1000 --gid 1000 --create-home --shell /bin/sh booktracker \
    && mkdir -p /app/data \
    && chown -R booktracker:booktracker /app

COPY --chown=booktracker:booktracker src ./src
COPY --chown=booktracker:booktracker main.py ./
COPY --chown=booktracker:booktracker scripts ./scripts

USER booktracker

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]

CMD ["uvicorn", "src.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
