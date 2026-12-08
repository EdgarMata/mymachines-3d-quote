# Build stage
FROM node:24-alpine@sha256:c20202e30389495313c0525dea9595a486ff2b09dda6bdf40bf95706e2498a54 AS build

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json ./

RUN npm ci

COPY frontend/ .

ARG VITE_SOURCE_REVISION=""
ENV VITE_SOURCE_REVISION=${VITE_SOURCE_REVISION}

RUN npm run build


# Production stage
FROM nginx:1.30.8-alpine-slim@sha256:e9eaa7298465eab06d618c51556fdcf3fb5061f9ff40bd28ee898fbd7ee7f900

LABEL org.opencontainers.image.title="My-Instant 3D Quote Frontend" \
    org.opencontainers.image.description="MyMachines 3D printing quotation frontend" \
    org.opencontainers.image.source="https://github.com/EdgarMata/mymachines-3d-quote" \
    org.opencontainers.image.licenses="AGPL-3.0-only" \
    org.opencontainers.image.vendor="MyMachines"

# Apply targeted Alpine 3.24 security fixes (zlib 1.4-r0, OpenSSL 3.5.10-r0, BusyBox 1.37.0-r32)
# without altering the pinned Nginx 1.30.8 package.
RUN apk upgrade --no-cache \
    busybox \
    busybox-binsh \
    libcrypto3 \
    libssl3 \
    ssl_client \
    zlib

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
