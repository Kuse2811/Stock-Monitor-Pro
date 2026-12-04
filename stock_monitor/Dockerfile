ARG BUILD_FROM=ghcr.io/home-assistant/aarch64-base-python:3.12-alpine3.20
FROM ${BUILD_FROM:-ghcr.io/home-assistant/aarch64-base-python:3.12-alpine3.20}

ENV PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg

RUN apk add --no-cache \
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
    && python3 -m pip install --no-cache-dir --break-system-packages \
        yfinance \
        pandas \
        numpy \
        matplotlib \
        cryptography \
        requests \
        pyyaml \
        websockets \
    && apk del gcc g++ musl-dev libffi-dev openssl-dev freetype-dev libpng-dev openblas-dev gfortran patch

WORKDIR /app
COPY ha_runtime.py license_client.py ntfy_notifier.py stock_monitor.py stock_monitor_click.js csv-upload-card.js run.sh /app/
RUN chmod +x /app/run.sh

CMD ["/app/run.sh"]
