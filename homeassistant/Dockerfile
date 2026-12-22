# Home Assistant builds this on the device. It needs nothing from the build
# folder: it downloads the source of this version (git tag v<version>) from
# GitHub and builds that. The build itself mirrors ../Dockerfile, minus the
# optional pre-baked extras (here run.sh installs those at start, from the app's
# options): when that file changes, change this one too.
FROM alpine:3 AS source

ARG BUILD_VERSION
# Override to build from another source tarball (used for local testing).
ARG SOURCE_URL=https://github.com/tristandostaler/Remote-Terminal-for-MeshCore/archive/refs/tags/v${BUILD_VERSION}.tar.gz

WORKDIR /src
RUN test -n "${BUILD_VERSION}" || { echo "BUILD_VERSION is not set" >&2; exit 1; } \
  && wget -qO /tmp/source.tar.gz "${SOURCE_URL}" \
  && tar -xzf /tmp/source.tar.gz --strip-components=1


FROM node:24-slim AS frontend-builder

ARG BUILD_VERSION

WORKDIR /build
COPY --from=source /src/frontend/package.json /src/frontend/package-lock.json /src/frontend/.npmrc ./
RUN npm ci
COPY --from=source /src/frontend/ ./
RUN VITE_COMMIT_HASH=v${BUILD_VERSION} npm run build


FROM python:3.14-slim

ARG BUILD_VERSION

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.6 /uv /usr/local/bin/uv
COPY --from=source /src/pyproject.toml /src/uv.lock ./
RUN uv sync --frozen --no-dev

RUN mkdir -p /app/data
RUN apt-get update && apt-get install -y --no-install-recommends jq libcodec2-1.2 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=source /src/app/ ./app/
COPY --from=source /src/remoteterm/ ./remoteterm/
COPY --from=source /src/LICENSES.md /src/run.sh ./
COPY --from=frontend-builder /build/dist ./frontend/dist
RUN chmod +x run.sh

# Shown as the commit on the About page and in debug reports.
ENV COMMIT_HASH=v${BUILD_VERSION}

EXPOSE 8000
CMD ["./run.sh"]

LABEL \
  io.hass.version="${BUILD_VERSION}" \
  io.hass.type="app" \
  io.hass.arch="aarch64|amd64"
