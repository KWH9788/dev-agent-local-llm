"""Check explicit negative UI assertions against the approval and cited plan steps."""

import re


_NEGATIVE = r'not visible|hidden|not shown|not displayed|absent|not present|not (?:in|on) the (?:list|table|dialog)'
_ENGLISH = re.compile(
    rf'(?:after (?P<event>[^,]+),\s*)?(?P<subject>[^,;]+?)\s+(?:is|are)\s+(?P<negative>{_NEGATIVE})',
    re.IGNORECASE,
)
_KOREAN = re.compile(
    r'(?:(?P<event>새로고침) 후[,]?\s*)?(?P<subject>"[^"]+"|“[^”]+”)\s*(?:이|가|은|는)?\s*'
    r'(?P<negative>보이지 않는다|표시되지 않는다|존재하지 않는다|목록에 없다|표에 없다)'
)
_HIDDEN = {'not visible', 'hidden', 'not shown', 'not displayed', '보이지 않는다', '표시되지 않는다'}
_REGIONS = {'list': ('list', 'listbox'), 'table': ('table', 'grid'), 'dialog': ('dialog',)}
_RELOAD_STEP = re.compile(r'(?:^|[.!?]\s+|\b(?:and|then)\s+)(?:reload|refresh)\b|새로고침한다', re.I)


def from_approval(text, approved_steps):
    match = _ENGLISH.fullmatch(text.rstrip('.!。！')) or _KOREAN.fullmatch(text.rstrip('.!。！'))
    if match is None:
        return None
    raw = match['subject'].strip()
    quoted = (raw[:1], raw[-1:]) in {('"', '"'), ("'", "'"), ('“', '”'), ('‘', '’')}
    literal = raw[1:-1] if quoted else raw
    if not literal or len(literal) > 500:
        return None
    name = rf'(?<!\w){re.escape(literal)}(?!\w)'
    if not quoted and (re.search(r'\b(?:the|a|an|and|or|it|they|both|all|any|no)\b', literal, re.I)
                       or not any(re.search(name, step, re.I) for step in approved_steps)):
        return None

    negative = match['negative'].lower()
    region = 'list' if negative == '목록에 없다' else 'table' if negative == '표에 없다' else negative.split()[-1]
    event = (match['event'] or '').lower()
    reload = event in ('reload', 'reloading', 'refresh', 'refreshing', '새로고침')
    procedures = [i for i, step in enumerate(approved_steps, 1)
                  if re.search(rf'{name}\s+(?:is|are)\s+(?:{_NEGATIVE})(?!\w)', step, re.I)]
    if reload:
        procedures = [i for i, step in enumerate(approved_steps, 1) if _RELOAD_STEP.search(step)]
    source_step = len(approved_steps) if not event else procedures[0] if len(procedures) == 1 else None
    earlier_visibility = [i for i, step in enumerate(approved_steps, 1)
                          if re.search(rf'{name}\s+(?:is|are)\s+(?:visible|listed|shown|displayed)(?!\w)', step, re.I)]
    hidden = negative in _HIDDEN
    return {'target_text': literal, 'property': 'visible' if hidden else 'count',
            'value': False if hidden else 0, 'within_roles': list(_REGIONS.get(region, ())),
            'source_step': source_step, 'after_reload': reload, 'previous_visibility_steps': earlier_visibility}


def final_observation_schema(conditions, source_step, default):
    """Constrain one exact observation when both its target and approved stage are known."""
    obligations = [row['negative_observation'] for row in conditions if 'negative_observation' in row]
    negative = [item for item in obligations if item['source_step'] == source_step]
    earlier = [item for item in obligations if item['source_step'] is not None and source_step < item['source_step']
               and source_step in item['previous_visibility_steps']]
    candidates = negative or earlier
    if len(candidates) != 1:
        return default
    item = candidates[0]
    value = item['value'] if negative else True
    properties = {
        'op': {'type': 'string', 'const': 'expect'},
        'property': {'type': 'string', 'const': item['property'] if negative else 'visible'},
        'value': {'type': 'boolean' if type(value) is bool else 'integer', 'const': value},
        'target': {'type': 'object', 'properties': {'by': {'type': 'string', 'const': 'text'},
                   'value': {'type': 'string', 'const': item['target_text']}},
                   'required': ['by', 'value'], 'additionalProperties': False},
    }
    if item['within_roles']:
        properties['within'] = {'type': 'object', 'properties': {'by': {'type': 'string', 'const': 'role'},
                                'value': {'type': 'string', 'enum': item['within_roles']},
                                'name': {'type': 'string', 'minLength': 1, 'maxLength': 500}},
                                'required': ['by', 'value'], 'additionalProperties': False}
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


def has_observation(obligation, procedures, references):
    def same_text(step):
        target = step.get('target', {})
        name = target.get('name') if target.get('by') == 'role' else target.get('value')
        return isinstance(name, str) and name.split() == obligation['target_text'].split()

    def lookup(step, key):
        return {name: value for name, value in (step.get(key) or {}).items() if value is not None}

    for ref in references:
        source, index = ref['source_step'], ref['step_index']
        block = procedures[source - 1]['steps']
        step = block[index - 1]
        if step['op'] != 'expect' or not same_text(step) or step['property'] != obligation['property']:
            continue
        if type(step.get('value')) is not type(obligation['value']) or step['value'] != obligation['value']:
            continue
        if step['property'] == 'count' and step['target']['by'] != 'text':
            continue  # Role locators may exclude hidden matches.
        roles = obligation['within_roles']
        within = lookup(step, 'within')
        if (roles and within.get('value') not in roles) or (not roles and within):
            continue
        required_step = obligation['source_step']
        if required_step is not None and (source != required_step or any(s['op'] != 'expect' for s in block[index:])):
            continue
        preceding = [(pos, operation) for pos, procedure in enumerate(procedures[:source], 1)
                     for operation in (procedure['steps'] if pos < source else block[:index - 1])]
        if obligation['after_reload'] and not any(s['op'] == 'reload' for _, s in preceding):
            continue
        earlier = [pos for pos in obligation['previous_visibility_steps'] if pos < source]
        if earlier and not any(pos in earlier and s['op'] == 'expect' and same_text(s)
                               and lookup(s, 'within') == within and lookup(s, 'target') == lookup(step, 'target')
                               and (s['property'] == 'visible' and s.get('value') is True
                                    or s['property'] == 'text' and bool(s.get('value', s['target'].get('value'))))
                               for pos, s in preceding):
            continue
        return True
    return False
