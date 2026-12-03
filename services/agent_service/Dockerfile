# Build context: ./services  (so the shared lib can be copied)
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY common /common
COPY agent_service/requirements.txt ./requirements.txt
RUN pip install /common -r requirements.txt

COPY agent_service/agent_service ./agent_service
RUN useradd --uid 10001 --no-create-home appuser && mkdir -p /data && chown appuser /data
USER appuser
# ANTHROPIC_API_KEY is injected at runtime (secret); without it the agent runs in mock mode.
ENV DATABASE_URL=sqlite:////data/agent.db AGENT_MODEL=claude-opus-5-5 AGENT_EFFORT=medium
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "agent_service.main:app", "--host", "0.0.0.0", "--port", "8000"]
