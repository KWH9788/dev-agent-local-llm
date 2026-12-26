FROM python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258
RUN apt-get update && apt-get install -y --no-install-recommends chromium fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/pilot
ADD https://github.com/code-philia/WebTestPilot.git#26ed5ad8f4f4325bfb47c44e2c796ad2dd6cc559:webtestpilot ./
RUN pip install --no-cache-dir baml-py==0.216.0 playwright==1.60.0 pillow==12.1.1 \
    pydantic==2.12.5 python-dotenv==1.2.1 PyYAML==6.0.2 Levenshtein==0.27.1 zss==1.2.0
COPY config/qa/next_assertions.py ./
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
COPY src/backend/dev_agent/__init__.py /app/dev_agent/
COPY src/backend/dev_agent/engines/__init__.py /app/dev_agent/engines/
COPY src/backend/dev_agent/engines/qa/__init__.py /app/dev_agent/engines/qa/
COPY src/backend/dev_agent/engines/qa/next/ /app/dev_agent/engines/qa/next/
USER 10001:10001
RUN python - <<'PY'
from playwright.sync_api import sync_playwright
from dev_agent.engines.qa.next.policy import change_field
with sync_playwright() as driver:
    browser = driver.chromium.launch(executable_path="/usr/bin/chromium")
    page = browser.new_page()
    page.set_content("""
      <label>설명<input></label>
      <label>상태<select><option>초안</option><option>공개</option></select></label>
      <button onclick="document.querySelector('output').textContent =
        document.querySelector('input').value + document.querySelector('select').value">저장</button>
      <output></output>
      <label>암호<input type=password></label>
      <label>중복<input></label><label>중복<input></label>""")
    change_field(page, "fill", "설명", "자료")
    change_field(page, "select", "상태", "공개")
    page.get_by_role("button", name="저장").click()
    assert page.locator("output").inner_text() == "자료공개"
    for name in ("암호", "중복", "상태"):
        try:
            change_field(page, "fill", name, "금지")
        except ValueError:
            continue
        raise AssertionError("Unsafe field accepted")
    browser.close()
PY
