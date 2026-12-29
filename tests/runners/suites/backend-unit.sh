#!/usr/bin/env bash
# Backend unit and DB boundary suites grouped by domain engine.
set -euo pipefail
source "$(dirname "$0")/../lib/common.sh"
cd_repo_root

phase backend-tests
compose exec -T backend python -m unittest -v \
  tests.unit.requirements.test_interview \
  tests.unit.requirements.test_requirements \
  tests.unit.requirements.test_approval \
  tests.unit.development.test_generation \
  tests.unit.development.test_ui_assets \
  tests.unit.development.test_execution \
  tests.unit.development.test_day1 \
  tests.unit.development.test_official_docs \
  tests.unit.qa.test_verification \
  tests.unit.qa.test_browser \
  tests.unit.qa.test_browser_state \
  tests.unit.qa.test_delivery \
  tests.unit.qa.test_next_execution \
  tests.unit.qa.test_next_planner \
  tests.unit.qa.test_next_http \
  tests.unit.qa.test_next_reports \
  tests.unit.qa.test_next_worker \
  tests.unit.qa.test_qa_adapter \
  tests.unit.qa.test_qa_runner \
  tests.unit.platform.test_model_runtime \
  tests.unit.platform.test_worker_poll \
  tests.unit.platform.test_worker_command
