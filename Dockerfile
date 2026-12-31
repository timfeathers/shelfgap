FROM python:3.13-slim
WORKDIR /app
# smartmontools is only used by the optional drive health add-on.
RUN apt-get update && apt-get install -y --no-install-recommends smartmontools && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY shelfgap shelfgap
RUN useradd --uid 10001 shelfgap && mkdir /data /health /rename && chown shelfgap /data
USER shelfgap
ENV DATA_DIR=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8090
HEALTHCHECK --interval=60s --timeout=5s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://localhost:8090/healthz', timeout=4)"]
# One process on purpose: the sign-in and the library refresh keep their state in memory.
CMD ["gunicorn", "--no-control-socket", "--workers", "1", "--threads", "12", "--timeout", "300", "--bind", "0.0.0.0:8090", "shelfgap.app:create_app()"]
