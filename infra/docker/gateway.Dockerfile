FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY gateway/pyproject.toml ./
COPY gateway/src ./src
RUN pip install .
RUN useradd --system --uid 10002 --home /app gateway && chown -R gateway /app
USER gateway
EXPOSE 8100
CMD ["uvicorn", "--factory", "yrfp_gateway.app:create_app", "--host", "0.0.0.0", "--port", "8100"]
