# Imagem única do Painel Tributário (coletor, vigia, migrar e, depois, web).
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-group pg-local --no-install-project
COPY src ./src
COPY migracoes ./migracoes
COPY config ./config
RUN uv sync --frozen --no-dev --no-group pg-local \
    && useradd --system --uid 10001 painel \
    && mkdir -p /dados/originais && chown painel /dados/originais
USER painel
ENV PATH="/app/.venv/bin:$PATH" PAINEL_ARQUIVOS_DIR=/dados/originais
ENTRYPOINT ["painel"]
