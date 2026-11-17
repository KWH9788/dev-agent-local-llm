FROM mcr.microsoft.com/playwright/python:v1.56.0-noble@sha256:a7f6cf3ae520c9d670ad956572c13747ed5abdbba5123a01526f873ed1662528
COPY infra/tests/browser-requirements.lock /tmp/browser-requirements.lock
RUN pip install --no-cache-dir -r /tmp/browser-requirements.lock
ENV PYTHONDONTWRITEBYTECODE=1
USER pwuser
ENTRYPOINT ["python"]
