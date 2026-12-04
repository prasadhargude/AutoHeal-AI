# ==============================================================================
# AI Service — Dockerfile
# Python 3.12 Slim container for FastAPI microservice
# ==============================================================================
FROM python:3.12-slim

# Prevent Python from writing .pyc files and enable unbuffered logging
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/home/appuser/.local/bin:$PATH"

# Install curl for healthcheck
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN useradd -m -u 1000 appuser

WORKDIR /app
RUN chown -R appuser:appuser /app

# Copy dependencies
COPY ai-service/requirements.txt ./
USER appuser
RUN pip install --no-cache-dir --user -r requirements.txt
RUN pip install --no-cache-dir --default-timeout=120 --user "psycopg2-binary>=2.9.9"

# Copy application source and modules
COPY --chown=appuser:appuser ai-service/main.py ./
COPY --chown=appuser:appuser recovery_controller ./recovery_controller
COPY --chown=appuser:appuser ai_service ./ai_service
COPY --chown=appuser:appuser models ./models
COPY --chown=appuser:appuser data ./data
COPY --chown=appuser:appuser reports ./reports
COPY --chown=appuser:appuser experiments ./experiments
COPY --chown=appuser:appuser fault_injector ./fault_injector

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --retries=3 --start-period=5s \
    CMD curl -f http://localhost:8000/health || exit 1

CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
