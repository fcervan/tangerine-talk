FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_NO_CACHE=1

COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /uvx /bin/

WORKDIR /app

# O usuário da imagem é criado ANTES dos COPY: assim cada arquivo já nasce
# com o dono certo (`--chown`) e nenhuma camada duplica o venv. Um
# `chown -R /app` depois do `uv sync` copiaria os ~6 GB do venv para uma
# camada nova e a imagem dobraria de tamanho.
RUN useradd --create-home --uid 10001 appuser

COPY --chown=appuser:appuser pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY --chown=appuser:appuser app ./app
COPY --chown=appuser:appuser alembic ./alembic
COPY --chown=appuser:appuser alembic.ini ./alembic.ini

# Só o diretório de dados precisa de escrita: o volume `api_storage` é
# montado aqui (chave mestra, cache de áudio e de imagem).
RUN install -d -o appuser -g appuser /app/data/storage

USER appuser

ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
