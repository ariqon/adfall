FROM python:3.12-slim AS snapshot
WORKDIR /build
COPY prepare_database.py optimize_database.py case_text.py snapshot_2026.py db_validation.py document_pages.py ./
COPY arbetsdomstolen.db.xz ad_2026.json.xz ./
RUN python prepare_database.py

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    ADFALL_TRANSPORT=streamable-http \
    ADFALL_DB_PATH=/app/arbetsdomstolen.db

WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.10.9 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY --from=snapshot /build/arbetsdomstolen.db ./
COPY mcp_server.py case_text.py adfall_queries.py db_validation.py document_pages.py ./
COPY response_limits.py runtime_support.py server_config.py ./

RUN .venv/bin/python -c "import adfall_queries as m; \
    assert m.readiness()['case_index'] == 'full'; \
    assert m.database_stats()['cases_with_fulltext'] == 594; \
    assert m.search_ad_cases('AD 2025:53')[0]['malnummer'] == 'AD 2025 nr 53'; \
    assert m.get_ad_case('AD 2024:103', section='domslut')['section_start'] > 50000; \
    assert m.search_ad_cases('skyddsombud', year_from=2026); \
    assert m.get_ad_case('AD 2026:77', section='domslut')['original_heading'] == 'DOMSLUT'; \
    assert m.get_ad_case('AD 2026:59', section='domskäl')['document_type'] == 'Beslut'"

EXPOSE 8000
CMD ["/app/.venv/bin/python", "mcp_server.py"]
