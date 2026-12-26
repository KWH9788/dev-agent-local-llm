"""Seed two approved projects with a private development fixture for preview checks."""
import json
from unittest.mock import patch

from tests.fixtures.browser_storage_fixture import STORAGE_IMPLEMENTATION, content, files
from tests.unit.qa import test_browser_state


with patch.object(test_browser_state, 'content', content), patch.object(test_browser_state, 'files', lambda _: files()), \
        patch.object(test_browser_state, 'IMPLEMENTATION', STORAGE_IMPLEMENTATION):
    projects = []
    for title in ('Storage preview A', 'Storage preview B'):
        project, generation, _ = test_browser_state.seed(title=title)
        projects.append({'project': project, 'generation': str(generation), 'title': title})
    print(json.dumps(projects))
