FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

LABEL org.opencontainers.image.title="My-Instant 3D Quote Commercial Delivery"
LABEL org.opencontainers.image.licenses="AGPL-3.0-only"

# Apply targeted Debian trixie-security OpenSSL update (3.5.10-1~deb13u1) without adding packages.
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade \
    libssl3t64 \
    openssl \
    openssl-provider-legacy \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MYMACHINES_PROJECT_ROOT=/project APP_ENV=production
WORKDIR /app

COPY backend/app/__init__.py backend/app/api_config.py backend/app/commercial_worker.py /app/app/
COPY backend/app/services/__init__.py backend/app/services/commercial_features.py \
     backend/app/services/commercial_schema.py backend/app/services/estimate_store.py \
     backend/app/services/private_sqlite.py backend/app/services/commercial_analytics.py \
     backend/app/services/campaign_attribution.py \
     backend/app/services/estimate_inputs.py backend/app/services/printing_config.py \
     backend/app/services/delivery_outbox.py backend/app/services/email_delivery.py backend/app/services/odoo_delivery.py /app/app/services/
COPY LICENSE THIRD_PARTY_NOTICES.md /project/

USER 10001:10001
CMD ["python", "-m", "app.commercial_worker", "run"]
