FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    ADFALL_TRANSPORT=streamable-http \
    ADFALL_DB_PATH=/app/arbetsdomstolen.db

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.10.9 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY prepare_database.py optimize_database.py arbetsdomstolen.db.xz ./
RUN python prepare_database.py && rm arbetsdomstolen.db.xz

COPY mcp_server.py case_text.py ./

RUN .venv/bin/python -c "import mcp_server as m; assert m.app and m.readiness()['case_index'] == 'full'; assert m.search_ad_cases('AD 2025:53')[0]['malnummer'] == 'AD 2025 nr 53'; assert m.get_ad_case('AD 2024:103', section='domslut')['section_start'] > 50000"

EXPOSE 8000

CMD ["uv", "run", "--frozen", "--no-dev", "python", "mcp_server.py"]
