FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv && uv sync --frozen --no-dev --no-install-project && mkdir -p data
COPY src ./src
COPY frontend ./frontend
COPY scripts ./scripts
ENV PATH=/app/.venv/bin:$PATH PYTHONPATH=src TESTPILOT_DB=/app/data/testpilot.db TESTPILOT_AUTH_REQUIRED=1 TESTPILOT_DEV_MODE=0
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["python","-m","uvicorn","testpilot.api:app","--app-dir","src","--host","0.0.0.0","--port","8000"]
