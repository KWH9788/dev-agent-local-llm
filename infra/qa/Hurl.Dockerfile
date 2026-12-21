FROM python:3.12-slim-trixie
ARG TARGETARCH
RUN set -eu; case "$TARGETARCH" in \
    amd64) digest=c56222c8923d3940533ac3d7085f66cb6fa6c05639f33aaeef8d857ab70622f9 ;; \
    arm64) digest=74dce80fd6d9d6a8f70ec4af963c811184d35232798e1fe263897ecc4cf061dc ;; \
    *) exit 1 ;; esac; \
    python -c "import urllib.request; urllib.request.urlretrieve('https://github.com/Orange-OpenSource/hurl/releases/download/8.1.0/hurl_8.1.0_${TARGETARCH}.deb', '/tmp/hurl.deb')"; \
    echo "$digest  /tmp/hurl.deb" | sha256sum -c -; \
    apt-get update; apt-get install -y --no-install-recommends /tmp/hurl.deb; \
    hurl --version; rm /tmp/hurl.deb; rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
COPY src/dev_agent/qa_runner.py src/dev_agent/qa_engines.py /app/dev_agent/
USER 10001:10001
