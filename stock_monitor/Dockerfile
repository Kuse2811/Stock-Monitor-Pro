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

# Version wird von Home Assistant beim Build automatisch übergeben
# (--build-arg BUILD_VERSION=<version aus config.yaml>).
ARG BUILD_VERSION

COPY sm_paths.py ha_runtime.py license_client.py ntfy_notifier.py broker_utils.py stock_monitor.py \
     stock_monitor_click.js csv-upload-card.js stock_monitor_dashboard_modern.yaml run.sh /app/

RUN echo "${BUILD_VERSION:-0.0.0}" > /app/BUILD_VERSION \
    && chmod 0755 /app/run.sh

CMD ["/app/run.sh"]
