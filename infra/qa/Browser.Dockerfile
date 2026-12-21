FROM python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258
RUN apt-get update && apt-get install -y --no-install-recommends chromium \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/pilot
ADD https://github.com/code-philia/WebTestPilot.git#26ed5ad8f4f4325bfb47c44e2c796ad2dd6cc559:webtestpilot ./
RUN pip install --no-cache-dir baml-py==0.216.0 playwright==1.60.0 pillow==12.1.1 \
    pydantic==2.12.5 python-dotenv==1.2.1 PyYAML==6.0.2 Levenshtein==0.27.1 zss==1.2.0
COPY adapt.py ./
COPY qa_text.py src/webtestpilot/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/pilot/src HOME=/tmp
ENV OPENAI_MODEL_NAME=Qwen/Qwen3-Coder-30B-A3B-Instruct OPENAI_BASE_URL=http://127.0.0.1:8001/v1 OPENAI_API_KEY=local-only
RUN python adapt.py && baml-cli generate && python -c "from webtestpilot import WebTestPilot"
USER 10001:10001
