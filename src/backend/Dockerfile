FROM python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY src/backend/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY --chown=10001:10001 src/backend/dev_agent ./src/dev_agent
# Trusted host-UID bundle runners import these modules; host source may be private (0700).
RUN chmod -R a+rX /app/src
COPY --chown=10001:10001 tests/backend ./tests
ARG APP_REVISION=unknown
ENV APP_REVISION=$APP_REVISION
LABEL org.opencontainers.image.revision=$APP_REVISION
ENV PYTHONPATH=/app/src:/app
USER 10001:10001
CMD ["uvicorn", "dev_agent.main:app", "--host", "0.0.0.0", "--port", "8000"]
