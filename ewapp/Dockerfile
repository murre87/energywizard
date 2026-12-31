FROM python:3.11.18-slim-trixie@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d
# Container builds intentionally install as root; keep pip notices build-only.
ARG PIP_ROOT_USER_ACTION=ignore
ARG PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir --only-binary=:all: --upgrade pip==26.3 setuptools==84.2.1 wheel==0.46.3
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
# Plug-and-play versionskontroll: bilden vet själv vad den heter.
ENV EW_UPDATE_IMAGE=ghcr.io/murre87/energywizard-ewapp:latest EW_UPDATE_SERVICE=ewapp
# Bygghashen i bilden (2026-12-17): okänd version ska vara omöjlig att rapportera.
LABEL org.opencontainers.image.revision=$APP_VERSION
WORKDIR /ew
RUN pip install --no-cache-dir fastapi "opentelemetry-api<1.46" "uvicorn[standard]" requests sqlalchemy "psycopg[binary]" pandas "numpy<2.4" psycopg_pool "cryptography>=51.0.1"   # /api/plan importerar smartbox/nordpool.py -> logger.py (pandas) -> settings.py (psycopg_pool); push_notify.py importerar cryptography i funktioner (VAPID/WebPush); tests/test_ewapp_deps.py
COPY ewapp/ .
COPY smartbox/ /opt/energywizard/smartbox/
# Pillow behövs bara för att generera ikonerna vid bygge; det ska inte följa med i körtid
# (advisory GHSA-rr9w-vmjp-9cg9 2026-12-22, fix 13.1.0 ej släppt; ingen körtidskod importerar PIL).
RUN pip install --no-cache-dir pillow && python make_icons.py && pip uninstall -y pillow
EXPOSE 8502
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8502"]
