FROM python:3.13-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends cups-client fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir 'Pillow>=11.3,<14' \
    && useradd --system --create-home --user-group receiptpress \
    && mkdir -p /etc/xdg/receipt-press

ENV XDG_CONFIG_HOME=/etc/xdg \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY thermal_studio/ thermal_studio/
USER receiptpress
EXPOSE 8787
ENTRYPOINT ["python", "-m", "thermal_studio.web_server"]
CMD ["--bind", "0.0.0.0", "--port", "8787"]
