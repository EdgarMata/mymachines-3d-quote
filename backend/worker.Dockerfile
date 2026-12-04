FROM python:3.13-slim

LABEL org.opencontainers.image.title="My-Instant 3D Quote Commercial Delivery"
LABEL org.opencontainers.image.licenses="AGPL-3.0-only"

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
