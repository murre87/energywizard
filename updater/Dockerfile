# Uppdateringsvakten: egen liten bild med cosign för signaturverifiering.
# Körs bara via compose-profilen "uppdatering" (docker-socket = stor
# behörighet, därför opt-in och aldrig på som standard).
FROM python:3.11.18-slim-trixie@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
ARG COSIGN_VERSION=3.1.6
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && curl -fsSL -o /usr/local/bin/cosign \
       "https://github.com/sigstore/cosign/releases/download/v${COSIGN_VERSION}/cosign-linux-${TARGETARCH}" \
    && chmod +x /usr/local/bin/cosign \
    && apt-get purge -y curl && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY smartbox/update_trial.py smartbox/updater_agent.py smartbox/ew_settings.py smartbox/shadow.py ./
CMD ["python", "-u", "updater_agent.py"]
