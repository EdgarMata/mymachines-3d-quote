
# Build stage
FROM node:24-alpine AS build

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json ./

RUN npm ci

COPY frontend/ .

RUN npm run build


# Production stage
FROM nginx:1.30.8-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3

LABEL org.opencontainers.image.title="My-Instant 3D Quote Frontend" \
    org.opencontainers.image.description="MyMachines 3D printing quotation frontend" \
    org.opencontainers.image.source="https://github.com/EdgarMata/mymachines-3d-quote" \
    org.opencontainers.image.licenses="AGPL-3.0-only" \
    org.opencontainers.image.vendor="MyMachines"

COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY frontend/nginx-trusted-proxies.conf /etc/nginx/trusted-proxies.conf
COPY --chmod=755 frontend/15-validate-trusted-proxies.sh /docker-entrypoint.d/15-validate-trusted-proxies.sh

COPY --from=build /app/dist /usr/share/nginx/html

# Project license and third-party notices
COPY LICENSE /usr/share/nginx/html/LICENSE
COPY THIRD_PARTY_NOTICES.md /usr/share/nginx/html/THIRD_PARTY_NOTICES.md

# COPY and Vite's public-directory copy preserve restrictive source modes.
# Normalize only the public document root; workers need read/traverse, not write.
RUN find /usr/share/nginx/html -type d -exec chmod 0755 {} + \
    && find /usr/share/nginx/html -type f -exec chmod 0644 {} +

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
