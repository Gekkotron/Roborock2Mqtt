FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libffi-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --prefix=/install --no-cache-dir -r requirements.txt


FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY --from=builder /install /usr/local

WORKDIR /app
COPY main.py ha_discovery.py bridge.py roborock_bridge.py roborock_discovery.py safe_cache.py login.py ./

# /data belongs to the app user, so a fresh named volume mounted there is writable
RUN useradd --create-home --uid 1000 app && mkdir /data && chown app:app /data
USER app

CMD ["python", "bridge.py"]
