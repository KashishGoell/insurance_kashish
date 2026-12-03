# Build context: ./services  (so the shared lib can be copied)
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY common /common
COPY quote_service/requirements.txt ./requirements.txt
RUN pip install /common -r requirements.txt

COPY quote_service/quote_service ./quote_service
RUN useradd --uid 10001 --no-create-home appuser && mkdir -p /data && chown appuser /data
USER appuser
ENV DATABASE_URL=sqlite:////data/quote.db
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "quote_service.main:app", "--host", "0.0.0.0", "--port", "8000"]
