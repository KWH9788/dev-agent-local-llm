"""Run in the pinned model-server image to verify its actual JSON grammar semantics."""
import copy
import json
import sys

import xgrammar as xgr

payload = json.load(sys.stdin)
info = xgr.TokenizerInfo([bytes([i]) for i in range(256)] + [b'<eos>'], stop_token_ids=256)
compiled = xgr.GrammarCompiler(info, max_threads=2).compile_json_schema(json.dumps(payload['schema']))


def accepts(value):
    matcher = xgr.GrammarMatcher(compiled)
    return matcher.accept_string(json.dumps(value, ensure_ascii=False)) and matcher.accept_token(256)


assert accepts(payload['good'])
setup = copy.deepcopy(payload['good'])
setup['cases'][2]['steps'].insert(0, copy.deepcopy(setup['cases'][0]['steps'][0]))
setup['cases'][2]['steps'].append(copy.deepcopy(setup['cases'][0]['steps'][0]))
assert accepts(setup), 'Permission checks must allow setup and post-denial state checks'
missing_denial = copy.deepcopy(payload['good'])
missing_denial['cases'][2]['steps'][0]['expected']['status'] = 200
assert not accepts(missing_denial), 'The deployed decoder must enforce API denial'
duplicate = copy.deepcopy(payload['good'])
duplicate['cases'][2]['id'] = duplicate['cases'][0]['id']
assert not accepts(duplicate), 'Every approved scenario must retain its own identity'
print('PASS: deployed grammar accepts approved IDs and setup; rejects missing API denial and duplicate IDs')
