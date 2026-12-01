# C. elegans metabolism explorer: web app in a container (Sprint 4, US-11).
#
#   docker build -t celegans-web .
#   docker run --rm -p 8000:8000 celegans-web      ->  http://localhost:8000
#
# The container serves results that are already computed (rebuild/results).
# It does not run the model itself, which needs ~1 hour and several GB of RAM.

FROM python:3.14-slim

# No .pyc files, unbuffered logs, no pip cache or version check.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so code changes don't reinstall them.
COPY web/requirements.txt web/requirements.txt
RUN pip install -r web/requirements.txt gunicorn==23.0.0

# Only what the web app reads: its own code and the model's finished results.
COPY web/app.py web/app.py
COPY web/templates web/templates
COPY web/static web/static
COPY rebuild/data/published_lifespan.csv rebuild/data/published_lifespan.csv
COPY rebuild/results rebuild/results

# Run as an unprivileged user, not root.
RUN useradd --system --uid 10001 --no-create-home appuser
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=2)"

# gunicorn instead of Flask's development server; 2 workers is plenty for a demo.
CMD ["gunicorn", "--chdir", "web", "--bind", "0.0.0.0:8000", "--workers", "2", "app:app"]
