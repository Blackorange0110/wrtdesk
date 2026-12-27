ARG BASE_IMAGE=python:3.12-slim
FROM ${BASE_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WRTDESK_CONFIG=/app/config/config.yaml \
    WRTDESK_MESSAGES=/app/config/messages.yaml \
    WRTDESK_DATA_DIR=/app/data

RUN apt-get update \
    && apt-get install -y --no-install-recommends openssh-client ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY wrtdesk /app/wrtdesk
COPY config.example.yaml messages.ru.example.yaml routers.example.yaml /app/examples/

RUN useradd -m -u 10001 wrtdesk \
    && mkdir -p /app/data /app/config /app/keys \
    && chown -R wrtdesk:wrtdesk /app/data /app/keys

USER wrtdesk

HEALTHCHECK --interval=60s --timeout=5s --start-period=20s --retries=3 \
    CMD python -m wrtdesk.cli healthcheck || exit 1

ENTRYPOINT ["python", "-m", "wrtdesk.cli"]
CMD ["run"]
