"""Internal CRUD app and independent browser expectations for storage regressions."""
import copy

from dev_agent.engines.development.generation import code_model
from tests.fixtures.browser_fixture import IMPLEMENTATION, click, expect, action


STORAGE_IMPLEMENTATION = {**IMPLEMENTATION, 'storage': 'localStorage'}


def content():
    return {
        'purpose': 'Keep a short browser list of items.',
        'roles': [{'name': 'Visitor', 'permissions': ['Use without signing in.']}],
        'in_scope': ['Add, view, edit, delete, filter and save items.'],
        'out_of_scope': ['Accounts', 'Server storage'], 'open_questions': [],
        'requirements': [{'title': 'Browser item list', 'description': 'Save the list as browser JSON data. Edit fills Item with the current name.', 'scenarios': [
            {'kind': 'normal', 'steps': ['Add, filter, edit, reload, delete and reload.'],
             'expected': 'The edited item remains after reload. The deleted item stays absent.'},
            {'kind': 'exception', 'steps': ['Try to add a blank item.'],
             'expected': 'A required-name error appears and the list remains empty.'},
            {'kind': 'exception', 'steps': ['Save an item.', 'Corrupt the data in browser storage and reload.'],
             'expected': 'A stored-data error appears and the list opens empty.'},
            {'kind': 'exception', 'steps': ['Save an item.', 'Block browser storage writes. Try to add. Filter and clear the filter. Try to rename and delete. Reload.'],
             'expected': 'Each rejected write shows a storage error. Only the original item remains before and after reload, including when filtering.'},
            {'kind': 'permission', 'steps': ['Open the list without signing in.'],
             'expected': 'The visitor can see and use the Add button.'},
        ]}],
    }


def plan():
    def fill(label, value):
        return action('fill', 'label', label, value=value)

    def items(value):
        return expect('label', 'Items', 'text', value)

    def error(value):
        return expect('role', 'alert', 'text', value)

    steps = [
        [fill('Item', 'Quartz'), click('Add'), items('Quartz'),
         fill('Filter', 'Missing'), items(''), fill('Filter', ''), items('Quartz'),
         click('Edit'), expect('label', 'Item', 'value', 'Quartz'), fill('Item', 'Ochre'),
         {'op': 'expect', 'target': click('Rename')['target'], 'property': 'present', 'value': True}, click('Rename'),
         items('Ochre'), {'op': 'reload'}, items('Ochre'),
         click('Delete'), items(''), {'op': 'reload'}, items('')],
        [click('Add'), error('Name is required'), items('')],
        [fill('Item', 'Quartz'), click('Add'), items('Quartz'),
         {'op': 'corrupt_storage'}, {'op': 'reload'}, error('Stored data is unreadable'), items('')],
        [fill('Item', 'Quartz'), click('Add'), items('Quartz'), {'op': 'block_storage_writes'},
         fill('Item', 'Ochre'), click('Add'), error('Storage write failed'), items('Quartz'),
         fill('Filter', 'Ochre'), items(''), fill('Filter', ''), items('Quartz'),
         click('Edit'), fill('Item', 'Ochre'), click('Rename'), error('Storage write failed'), items('Quartz'),
         click('Delete'), error('Storage write failed'), items('Quartz'),
         fill('Filter', 'Ochre'), items(''), fill('Filter', ''), items('Quartz'),
         {'op': 'reload'}, items('Quartz')],
        [expect('text', 'Add', 'enabled', True)],
    ]
    cases = [{'id': f'REQ-001:{index}', 'steps': case_steps, 'coverage': [
        {'source_step': 1, 'step_indices': list(range(1, len(case_steps)+1)), 'rationale': 'Observe approved list behavior'}]}
        for index, case_steps in enumerate(steps, 1)]
    for index in (2, 3):
        cases[index]['coverage'] = [
            {'source_step': 1, 'step_indices': [1, 2, 3], 'rationale': 'Commit the initial item'},
            {'source_step': 2, 'step_indices': list(range(4, len(steps[index])+1)), 'rationale': 'Run approved storage setup and observe outcome'},
        ]
    cases[-1]['access'] = 'public'
    return {'schema_version': 6, 'cases': cases}


def files():
    source = {'README.md': 'Internal browser storage fixture.',
        'test_app.py': 'import unittest\nfrom pathlib import Path\n\nclass Assets(unittest.TestCase):\n'
                       '    def test_html_exists(self):\n        self.assertTrue(Path("static/index.html").is_file())\n',
        'static/index.html': '''<!doctype html><html lang="en"><meta charset="utf-8"><title>Browser list</title><body>
<h1>Browser list</h1><label>Item<input id="item"></label><label>Filter<input id="filter"></label>
<button id="add">Add</button><button id="edit">Edit</button><button id="rename">Rename</button><button id="delete">Delete</button>
<p><output aria-label="Items" id="items"></output></p><p role="alert" id="error"></p>
<script src="/static/main.js"></script></body></html>''',
        'static/main.js': '''const item = document.querySelector('#item');
const filter = document.querySelector('#filter');
const items = document.querySelector('#items');
const error = document.querySelector('#error');
let records = [];
try { records = JSON.parse(localStorage.getItem('browser-list') || '[]'); }
catch { error.textContent = 'Stored data is unreadable'; }
function render() {
  items.textContent = records.filter(value => value.includes(filter.value)).join(', ');
}
function save(next) {
  try { localStorage.setItem('browser-list', JSON.stringify(next)); }
  catch { error.textContent = 'Storage write failed'; return; }
  error.textContent = '';
  records = next;
  render();
}
function withName(change) {
  const value = item.value.trim();
  if (!value) { error.textContent = 'Name is required'; return; }
  save(change(value));
}
document.querySelector('#add').onclick = () => withName(name => [...records, name]);
document.querySelector('#edit').onclick = () => { item.value = records[0] || ''; };
document.querySelector('#rename').onclick = () => withName(name => [name, ...records.slice(1)]);
document.querySelector('#delete').onclick = () => save(records.slice(1));
filter.oninput = render;
render();
'''}
    return code_model.validate_artifact({'implementation': STORAGE_IMPLEMENTATION, 'files': source})[0]


def document():
    approved = copy.deepcopy(content())
    approved['requirements'][0]['id'] = 'REQ-001'
    return {'content': approved}
