FROM python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258
RUN apt-get update && apt-get install -y --no-install-recommends chromium \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/pilot
ADD https://github.com/code-philia/WebTestPilot.git#26ed5ad8f4f4325bfb47c44e2c796ad2dd6cc559:webtestpilot ./
RUN pip install --no-cache-dir baml-py==0.216.0 playwright==1.60.0 pillow==12.1.1 \
    pydantic==2.12.5 python-dotenv==1.2.1 PyYAML==6.0.2 Levenshtein==0.27.1 zss==1.2.0
COPY infra/qa/next_assertions.py ./
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/pilot/src:/app HOME=/tmp BAML_LOG=off
RUN python next_assertions.py && baml-cli generate && python -c "import webtestpilot"
RUN python - <<'PY'
from webtestpilot.assertion_api.oracle_execution.executor import execute
try:
    execute("", None)
except ValueError as error:
    assert str(error) == "missing generated assertion"
else:
    raise AssertionError("Missing checks must not be reported as a product defect")
PY
COPY backend/src/dev_agent/qa_next/ /app/dev_agent/qa_next/
USER 10001:10001
