ARG BUILD_FROM=ghcr.io/home-assistant/aarch64-base-python:3.12-alpine3.20
FROM ${BUILD_FROM}

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MPLBACKEND=Agg \
    TZ=Europe/Berlin

COPY requirements.txt /tmp/requirements.txt

RUN apk add --no-cache \
        libstdc++ \
        openblas \
        freetype \
        libpng \
        libgfortran \
        tzdata \
    && apk add --no-cache --virtual .build-deps \
        gcc \
        g++ \
        musl-dev \
        libffi-dev \
        openssl-dev \
        freetype-dev \
        libpng-dev \
        openblas-dev \
        gfortran \
        patch \
    && python3 -m pip install --no-cache-dir --break-system-packages -r /tmp/requirements.txt \
    && python3 -m pip check \
    && apk del .build-deps \
    && rm -f /tmp/requirements.txt

WORKDIR /app
COPY ha_runtime.py license_client.py ntfy_notifier.py broker_utils.py stock_monitor.py \
     stock_monitor_click.js csv-upload-card.js run.sh /app/
RUN chmod 0755 /app/run.sh

CMD ["/app/run.sh"]
