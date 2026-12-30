FROM python:3.13-slim-bookworm AS runtime

RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir 'Pillow>=11.3,<14' \
    && useradd --system --create-home --user-group receiptpress

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
EXPOSE 8787

FROM runtime AS thermal-zine-studio
COPY thermal_studio/__init__.py thermal_studio/bitmap.py thermal_studio/imaging.py \
     thermal_studio/tone_strip.py thermal_studio/web_server.py thermal_studio/zine.py \
     thermal_studio/zine_sources.py thermal_studio/
COPY thermal_studio/web/zine*.html thermal_studio/web/zine*.css thermal_studio/web/zine*.js thermal_studio/web/
COPY thermal_studio/zine_templates/*.json thermal_studio/zine_templates/
COPY thermal_studio/zine_fonts/ thermal_studio/zine_fonts/
COPY thermal_studio/zine_assets/*.jpg thermal_studio/zine_assets/
USER receiptpress
ENTRYPOINT ["python", "-m", "thermal_studio.web_server", "--zine-only"]
CMD ["--bind", "0.0.0.0", "--port", "8787"]

FROM runtime AS receipt-press
RUN apt-get update \
    && apt-get install -y --no-install-recommends cups-client \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /etc/xdg/receipt-press
ENV XDG_CONFIG_HOME=/etc/xdg
COPY thermal_studio/ thermal_studio/
USER receiptpress
ENTRYPOINT ["python", "-m", "thermal_studio.web_server"]
CMD ["--bind", "0.0.0.0", "--port", "8787"]
