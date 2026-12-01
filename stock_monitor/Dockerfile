ARG BUILD_FROM
FROM ${BUILD_FROM}

ENV PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg

RUN apk add --no-cache \
        gcc \
        musl-dev \
        libffi-dev \
        openssl-dev \
        freetype-dev \
        libpng-dev \
        openblas-dev \
        gfortran \
    && pip install --no-cache-dir \
        yfinance \
        pandas \
        numpy \
        matplotlib \
        cryptography \
        requests \
        pyyaml \
    && apk del gcc musl-dev libffi-dev openssl-dev freetype-dev libpng-dev openblas-dev gfortran

WORKDIR /app
COPY ha_runtime.py license_client.py ntfy_notifier.py stock_monitor.py run.sh /app/
RUN chmod +x /app/run.sh

CMD ["/app/run.sh"]
