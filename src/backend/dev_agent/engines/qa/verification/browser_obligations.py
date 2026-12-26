"""Check explicit UI observations against the approval and cited plan steps."""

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
_EMPTY = re.compile(r'(?:the )?(?P<region>list|table) (?:is empty|has no [\w-]+s)', re.I)
_EMPTY_REGION = re.compile(r'the (?:[\w-]+ ){0,3}(?P<region>list|table) is empty', re.I)
_ROW_BUTTON = re.compile(r'\beach\s+(?:row|item|entry)\s+has\s+(?:an?\s+)?buttons?\s+labell?ed\s+([^.!,?;]+)', re.I)
_OWN_BUTTONS = re.compile(r'\beach\s+(?:saved\s+)?[\w -]+?\s+(?:is visible )?with its own ([^.!?,;]+?) buttons?\b', re.I)
_EMPTY_AFTER_RELOAD = re.compile(
    r'\b(?:deletion leaves the (?:list|table) empty|the (?:list|table) is empty) after (?:a |the )?(?:reload|refresh)[.!]?$',
    re.I,
)
_FINAL_CLICK = re.compile(r'\bclick\s+(?P<button>[^.,;!?]+)$', re.I)
_VISIBLE = re.compile(
    r'(?P<event>after (?:reload(?:ing)?|refresh(?:ing)?)(?: the page)?,\s*)?(?P<subject>[^,;]+?) is visible'
    r'(?: in the (?P<region>list|table|dialog))?', re.I,
)
_ITEM_ROLES = {'list': ('listitem',), 'listbox': ('option',), 'table': ('row',), 'grid': ('row',)}
_DATA_CELL = {'table': 'cell', 'grid': 'gridcell'}
_PREFILL = re.compile(r'\b(?:presents|prefills|fills) (?:its|the selected (?:row|item|entry)\'s) '
                      r'(?:name|title|value|label) (?:in|into) (?:the )?([^.!?,;]+?) (?:input|field)\b', re.I)
_ROW_ACTION = re.compile(r'\bclick (?:the )?(?P<button>[^,.]+?) in (?:the )?(?P<record>[^,.]+?) '
                         r'(?:row|item|entry),\s*(?:then\s+)?(?:enter|type|fill)\b', re.I)
_EDITOR_BUTTON = re.compile(r'\s+and (?:an? |the )?([^.!?,;]+?) button\b', re.I)
_EDIT_TRANSITION = re.compile(
    r'(?:^|(?<=[.!?])\s+)(?P<open>[A-Z][a-z]+) puts the selected '
    r'(?:name|title|value|label) in (?P<field>[^.!?,;]+?) and (?:enables|shows|displays) '
    r'(?:an? |the )?(?P<submit>[^.!?,;]+?) button\b',
)
_BLOCK_STORAGE = re.compile(r'^block (?:browser storage|localStorage) writes\b', re.I)
_CORRUPT_STORAGE = re.compile(r'^corrupt [^.!?;]+\b(?:browser storage|localStorage)\b', re.I)
_SUBSTRING_QUERY = re.compile(
    r'\b(?P<action>filter|search)(?:ing)?\s+(?:shows|displays|returns)\s+only\s+'
    r'[^.!?;]+?\b(?:containing|that contain)\s+(?:the\s+)?(?:entered|query)\s+text\b', re.I,
)
_EXPLICIT_EMPTY_LOOKUP = re.compile(
    r'\b(?:lookup|search|query|request)\b[^.!?\n]*\b(?:returns?|yields?)\s+(?:an?\s+empty\s+result|no\s+(?:results|records|observations))\b'
    r'|결과가\s*없는[^.!?\n]*조회', re.IGNORECASE,
)
_CONTROL = r'input|field|checkbox|radio(?: button)?|switch|select|combobox|listbox'
_NAME_LITERAL = r'(?:"[^"\n]+"|“[^”\n]+”|\x27[^\x27\n]+\x27|‘[^’\n]+’)'
_PLAIN_LABEL = r'(?-i:[A-Z])[\w:-]*(?: (?!and\b|or\b|if\b|when\b|using\b)[\w:-]+){0,5}'
_LABEL_CONTROL = re.compile(
    rf'(?:^|(?<=[.!?])\s+)Label the (?P<subject>(?:[\w-]+ )*?(?:{_CONTROL}))\s+'
    rf'(?P<name>{_NAME_LITERAL}|{_PLAIN_LABEL})(?=\s*[.!?]|\s*$)',
    re.I,
)
_EXACT_CONTROL_NAME = re.compile(
    rf'(?:\b(?:{_CONTROL}) (?:has|must have) (?:the |an )?accessible name\s+(?:exactly\s+)?'
    rf'|(?:입력(?:란|창)?|체크박스|라디오 버튼|스위치|선택란)의\s+접근\s*가능한\s*이름은\s*(?:정확히\s*)?)'
    rf'(?P<name>{_NAME_LITERAL})',
    re.I,
)
_INITIAL_DISPLAY = re.compile(rf'(?:처음에는|초기에는)\s+(?P<label>{_NAME_LITERAL})[^.!?。]*표시한다')
_INITIAL_DISPLAY_EN = re.compile(rf'\b(?:initially|on first load),?\s+(?:show|display)\s+(?P<label>{_NAME_LITERAL})', re.I)
_RETAINED_DISPLAY = re.compile(r'확정된\s+(?P<label>[^.!?,]+?)(?:과|와)\s+편집 상태가 유지된다')
_SAVED_DISPLAY = re.compile(r'저장하면\s+(?P<label>[^.!?,]+?)(?:과|와)\s+[^.!?,]+? 버튼이 표시된다')
_BUTTON_PROCEDURE = re.compile(rf'^(?P<label>{_NAME_LITERAL}|[^.!?,]+?)(?:을|를)\s+누른다[.!。]?$')
_EXACT_BUTTON_NAME = re.compile(rf'(?:^|[.!?。]\s+)[^.!?。]*?(?:조작|버튼)(?:의)?\s+이름은\s+정확히\s+(?P<name>{_NAME_LITERAL})(?:이다|다)(?=[.!?。]|$)', re.I)
_CLICK_PROCEDURE = re.compile(rf'^(?:click|press) (?:the )?(?P<label>{_NAME_LITERAL}|{_PLAIN_LABEL})(?: button)?[.!]?$', re.I)
_CLICK_CONTEXT = re.compile(r'\s+(?:again|(?P<state>on the initially [\w -]+ screen))\s*$', re.I)
_PUBLIC_CONTEXT = re.compile(r'^without (?:signing in|logging in|credentials),\s+', re.I)
_PUBLIC_OPEN = re.compile(r'^open without (?:signing in|logging in|credentials) and\s+', re.I)
_PUBLIC_SCREEN_OPEN = re.compile(
    r'^open (?:the [\w -]+ )?without (?:signing in|logging in|credentials)[.!]?$'
    r'|^(?:인증|로그인) 없이 [^.!?。]+ (?:연다|열어 본다)[.!。]?$', re.I)
_ORDERED_ACTION = re.compile(r'\s+(?:and(?: then)?|then)\s+(?=(?:click|press|reload|refresh)\b)', re.I)
_RELOAD_ACTION = re.compile(r'(?:reload|refresh)(?: the page)?|새로고침한다', re.I)
_LITERAL_INPUT = re.compile(rf'enter (?P<value>{_NAME_LITERAL}|[\w-]+) (?:in|into) (?P<field>{_NAME_LITERAL}|{_PLAIN_LABEL})', re.I)
_EMPTY_INPUT = re.compile(rf'leave (?P<field>{_NAME_LITERAL}|{_PLAIN_LABEL}) empty', re.I)
_LOCAL_LITERAL_INPUT = re.compile(rf'(?P<field>[^.!?,;]{{1,100}}?)에\s+(?P<value>{_NAME_LITERAL}|[+-]?\d+(?:\.\d+)?)(?:을|를)\s+입력한다')
_LOCAL_EMPTY_INPUT = re.compile(r'(?P<field>[^.!?,;]{1,100}?)(?:을|를)\s+(?:비운다|비워 둔다)')
_ADD_DECLARATION = re.compile(r'(?:^|(?<=[.!?])\s+)Provide an? (?P<button>Add(?: [\w-]+){0,5}) button[.!?]', re.I)
_SAVED_RECORD_ABSENCE = re.compile(r'\bno (?:[\w-]+ ){1,3}is saved[.!]?$', re.I)
_BLANK_SUBMISSION = re.compile(r'\b(?:add|save|submit|create)\b[^.!?]*\b(?:blank|empty)\b', re.I)
_LAYOUT_COUNT = re.compile(r'\b(?:one|two|three|number of|count of|\d+) (?:lists?|tables?|grids?)\b', re.I)
_PUBLIC_BUTTON = re.compile(
    rf'^(?:use (?P<english>{_NAME_LITERAL}|{_PLAIN_LABEL}) without (?:credentials|logging in)'
    r'|로그인 없이 (?P<korean>[^.!?,]+?)(?:을|를) 사용할 수 있다)[.!。]?$', re.I,
)


def approved_control_names(description, procedures):
    """Bind an explicit control declaration to the first approved procedure that uses it."""
    obligations = []
    for pattern in (_LABEL_CONTROL, _EXACT_CONTROL_NAME):
        for match in pattern.finditer(description):
            name = match['name'].strip()
            if re.fullmatch(_NAME_LITERAL, name):
                name = name[1:-1]
            if not name.strip():
                continue
            references = [name]
            if 'subject' in match.groupdict():
                subject = re.sub(rf'(?:^|\s+)(?:{_CONTROL})$', '', match['subject'], flags=re.I)
                if subject:
                    references.append(subject)
            for source, text in enumerate(procedures, 1):
                if any(re.search(rf'(?<!\w){re.escape(ref)}(?:을|를|에|이|가|은|는)?(?!\w)', text, re.I)
                       for ref in references):
                    obligation = {'source_step': source, 'value': name, 'approved_text': match[0].strip()}
                    if obligation not in obligations:
                        obligations.append(obligation)
                    break
    return obligations


def observes_control_name(obligation, steps, cited_steps):
    """Check the actual name independently before an operation relying on that name."""
    name = obligation['value']
    for index, step in enumerate(steps, 1):
        target = step.get('target', {})
        if step['op'] == 'expect':
            if (index in cited_steps and step['property'] == 'accessible_name' and step['value'] == name
                    and target.get('by') in ('role','input') and target.get('name') is None):
                return True
        elif target.get('name') == name or (target.get('by') == 'label' and target.get('value') == name):
            return False
    return False


EDITABLE_ROLES = ('textbox', 'searchbox', 'spinbutton')


def align_editable_observations(obligations, procedures, description, ui_interface, opener=None):
    """Keep an undeclared editable role and its expected name independent."""
    roles = EDITABLE_ROLES
    if (len(obligations) != 1 or not ui_interface or ui_interface.get('truncated')
            or ui_interface.get('discovery_errors_present')
            or any(control['role'] in roles for control in ui_interface['controls'])
            or re.search(r'\b(?:textbox|searchbox|spinbutton|numeric input|search field)\b|숫자\s*입력|검색\s*입력',
                         description, re.I)):
        return
    steps = [step for block in procedures for step in block['steps']]
    editable = {'by': 'input', 'value': 'editable'}
    name = obligations[0]['value']
    def named_input(target):
        return (target.get('by') == 'label' and target.get('value') == name
                or target.get('by') == 'role' and target.get('value') in roles and target.get('name') == name)

    fills = [step for step in steps if step['op'] == 'fill']
    if not fills or any(step.get('within') or (
            step['target'] != editable and not named_input(step['target'])) for step in fills):
        return
    for step in fills:
        step['target'] = editable.copy()
    for step in steps:
        if step['op'] != 'expect' or step.get('within') or step.get('has'):
            continue
        target = step['target']
        if (step['property'] == 'accessible_name' and step['value'] == name
                and target.get('value') in roles) or (
                step['property'] in ('value', 'visible', 'enabled') and named_input(target)):
            step['target'] = editable.copy()
    opening = procedures[0]['steps']
    first_action = next((i for i, step in enumerate(opening) if step['op'] != 'expect'), len(opening))
    if opener and first_action < len(opening) and clicks_button(opening[first_action], opener):
        deferred = [step for step in opening[:first_action] if step['target'] == editable
                    and step['property'] in ('value', 'accessible_name', 'visible', 'enabled')
                    and step['value'] is not False]
        if deferred:
            opening[:] = [step for step in opening[:first_action] if step not in deferred] + [
                opening[first_action], *deferred, *opening[first_action + 1:]]


def explicitly_event_scoped(text):
    """Identify clauses with explicit checkpoints and leave mixed timing to content review."""
    if re.search(r'["“”]|\b(?:always|every|throughout|continuously|at all times)\b', text, re.I):
        return False
    event = (r'(?:clicking [^,]+|the (?:first|second|third) click|'
             r'(?:an? |the )?(?:creation|submission|saving|deletion|reload(?:ing)?|refresh(?:ing)?))')
    condition = text.strip().rstrip('.!?')
    if re.match(rf'^after {event},\s+', condition, re.I):
        return ',' not in condition.split(',', 1)[1] and not re.search(
            r'\b(?:and|but|while)\b', condition.split(',', 1)[1], re.I)
    clauses = re.split(r',\s+(?:and\s+)?', condition)
    return all(
        not re.search(r'\b(?:and|but|while)\b', clause, re.I)
        and re.search(rf'\b(?:after {event}|survives? (?:an? |the )?(?:reload|refresh))$', clause, re.I)
        for clause in clauses
    )


def screen_checkpoints(text):
    """Read an explicit sequence from the initial display through named clicks."""
    parts = re.split(r'\s*(?:->|→)\s*', text.rstrip('.!。'))
    if len(parts) < 2:
        return []
    initial = re.fullmatch(r'(?:초기|initially)[: ,]+\s*(.+)', parts[0], re.I)
    if not initial:
        return []
    checkpoints = [{'text': initial[1].strip(' "\'“”')}]
    for part in parts[1:]:
        click = (re.fullmatch(r'(.+?)\s+(?:버튼\s+)?클릭\s+후[:,]?\s+(.+)', part, re.I)
                 or re.fullmatch(r'after clicking (.+?),\s+(.+)', part, re.I))
        if not click:
            return []
        checkpoints.append({'after_click': click[1].strip(' "\'“”'), 'text': click[2].strip(' "\'“”')})
    return checkpoints if all(all(row.values()) for row in checkpoints) else []


def checkpoint_controls(description, checkpoints):
    """Tie explicit exclusive enablement to the displayed states in the sequence."""
    states = {row['text'] for row in checkpoints}
    for text in re.split(r'(?<=[.!?。])\s+|\n+', description):
        rule = (re.fullmatch(r'(.+?) 버튼(?:은|는) (.+?) 상태일 때만 활성화된다[.。]?', text)
                or re.fullmatch(r'(?:the )?(.+?) button is enabled only when (.+?) is displayed[.]?', text, re.I))
        if not rule:
            continue
        name, state = (value.strip(' "\'“”') for value in rule.groups())
        if name and state in states and len(states) > 1:
            yield text, [{**row, 'control': name, 'enabled': row['text'] == state} for row in checkpoints]


def approved_state_setup(scenario, related):
    """Find an unambiguous approved click sequence for an exception's starting state."""
    if scenario['kind'] != 'exception' or len(scenario['steps']) < 2:
        return None
    step = scenario['steps'][0].strip().rstrip('.。')
    start = (re.fullmatch(r'화면이 (.+?) 상태일 때', step)
             or re.fullmatch(r'when (.+?) is (?:visible|displayed)', step, re.I))
    if not start:
        return None
    state = start[1].strip(' "\'“”')
    paths = set()
    for normal in related:
        if normal['kind'] != 'normal':
            continue
        for sentence in re.split(r'(?<=[.!?。])\s+|\n+', normal['expected']):
            clicks = []
            for row in screen_checkpoints(sentence):
                if 'after_click' in row:
                    clicks.append(row['after_click'])
                if row['text'] == state:
                    paths.add(tuple(clicks))
                    break
    if len(paths) == 1 and (clicks := next(iter(paths))):
        return state, [{'op': 'click', 'name': name} for name in clicks]
    return None


def state_setup_observations(scenario, state, final_click):
    """Anchor a compound outcome with a literal message and unchanged display."""
    text = scenario['expected'].strip().rstrip('.。')
    pattern = (rf'(.+?) 안내 메시지 표시 및 {re.escape(state)} 상태 유지'
               rf'|({_NAME_LITERAL}) is displayed and {re.escape(state)} remains visible')
    match = re.fullmatch(pattern, text, re.I)
    if not match:
        return []
    message = (match[1] or match[2]).strip(' "\'“”')
    return [screen_text_observation(value, len(scenario['steps']), final_click) for value in (message, state)]


def screen_text_observation(text, source, button):
    return {'source_step': source, 'target_text': text, 'property': 'visible', 'value': True,
            'within_roles': [], 'after_reload': False, 'previous_visibility_steps': [], 'after_button': button}


def public_transition_outcome(scenario, actions, related):
    """Use the display from a matching approved transition for a public click."""
    if scenario['kind'] != 'permission' or len(actions) != 1 or actions[0]['op'] != 'click':
        return None
    text = scenario['expected'].strip().rstrip('.。')
    result = (re.fullmatch(r'(.+?) 상태로 변경(?:됨|된다)', text)
              or re.fullmatch(r'(?:the )?(?:display|screen) changes to (.+)', text, re.I))
    if not result:
        return None
    state = result[1].strip(' "\'“”')
    control = actions[0]['name']
    for normal in related:
        if normal['kind'] != 'normal':
            continue
        for sentence in re.split(r'(?<=[.!?。])\s+|\n+', normal['expected']):
            if {'text': state, 'after_click': control} in screen_checkpoints(sentence):
                return screen_text_observation(state, len(scenario['steps']), control)
    return None


def screen_checkpoint_references(checkpoints, procedures, references):
    interval = 0
    observed = {}
    cited = {(ref['source_step'], ref['step_index']) for ref in references}
    for block in procedures:
        for index, step in enumerate(block['steps'], 1):
            if step['op'] != 'expect':
                interval += 1
                if interval >= len(checkpoints) or not clicks_button(step, checkpoints[interval]['after_click']):
                    return []
            elif (block['source_step'], index) in cited:
                row = checkpoints[interval]
                target = step['target']
                if 'control' in row:
                    matches = (step['property'] == 'enabled' and step['value'] is row['enabled']
                               and all(target.get(key) == value
                                       for key, value in current_button(row['control']).items()))
                else:
                    matches = ((step['property'] == 'text' and step.get('value', target.get('value')) == row['text'])
                               or (step['property'] == 'visible' and step['value'] is True
                                   and target == {'by': 'text', 'value': row['text']}))
                if matches:
                    observed[interval] = {'source_step': block['source_step'], 'step_index': index}
    return list(observed.values()) if len(observed) == len(checkpoints) else []


def add_checkpoint_controls(conditions, procedures):
    references = [{'source_step': block['source_step'], 'step_index': index}
                  for block in procedures for index, step in enumerate(block['steps'], 1) if step['op'] == 'expect']
    insertions = {}
    for condition in conditions:
        checkpoints = condition.get('screen_checkpoints', [])
        if not checkpoints or 'control' not in checkpoints[0]:
            continue
        states = [{key: value for key, value in row.items() if key in ('text', 'after_click')} for row in checkpoints]
        positions = screen_checkpoint_references(states, procedures, references)
        for row, position in zip(checkpoints, positions):
            key = (position['source_step'] - 1, position['step_index'])
            insertions.setdefault(key, []).append({
                'op': 'expect', 'target': current_button(row['control']), 'property': 'enabled', 'value': row['enabled'],
            })
    for (source, index), observations in sorted(insertions.items(), reverse=True):
        procedures[source]['steps'][index:index] = observations


def explicitly_empty_lookup(approved_steps):
    return len(approved_steps)==1 and bool(_EXPLICIT_EMPTY_LOOKUP.search(approved_steps[0]))


def public_result_literal(candidate, approved_expected, requirement_description):
    """Resolve display prose and appended aliases using literal wording in the approval."""
    if not isinstance(candidate,str) or candidate in requirement_description:
        return candidate
    alias=re.fullmatch(r'([^()]+?)\s+\([^()]+\)',candidate)
    if alias and alias[1] in requirement_description:
        return alias[1]
    sentence=candidate.rstrip('.。')
    if sentence != approved_expected.strip().rstrip('.。'):
        return candidate
    for pattern in (r'(.+?)(?:이|가)\s+표시된다', r'(.+?)\s+is\s+(?:shown|displayed)'):
        display=re.fullmatch(pattern,sentence,re.IGNORECASE)
        if display:
            literal=display[1].strip(' "“”')
            if literal in requirement_description:
                return literal
    return candidate


def storage_setup(text):
    if _BLOCK_STORAGE.search(text):
        return 'block_storage_writes'
    if _CORRUPT_STORAGE.search(text):
        return 'corrupt_storage'
    return None


def storage_query_target(description, procedures, interface):
    """Identify a unique, explicitly approved substring-query input."""
    rule = _SUBSTRING_QUERY.search(description)
    if not rule or not interface or interface.get('truncated') or interface.get('discovery_errors_present'):
        return None
    labels = []
    for control in interface['controls']:
        label = control['label']
        approved = label.rstrip(': ').strip()
        if control['role'] not in ('textbox', 'searchbox') or not re.match(
            rf'{rule["action"]}\b', approved, re.I
        ):
            continue
        name = re.escape(approved)
        use = rf'^\s*(?:enter|type)\s+[^.!?;]+?\s+(?:in|into)\s+["“\']?{name}["”\']?\s*\.\s*(?:verify|confirm|check)\b'
        if (re.search(rf'\b(?:input|field)\s+labell?ed\s+["“\']?{name}(?!\w)', description, re.I)
                and any(re.search(use, procedure, re.I) for procedure in procedures)):
            labels.append(label)
    if len(labels) == 1:
        return {'by': 'label', 'value': labels[0]}
    return None


def storage_readback(case, conditions, query):
    """Recheck approved nonmembership after querying the rejected input."""
    steps = case['steps']
    last_procedure = case['coverage'][-1]
    start = last_procedure['step_indices'][0] - 1
    tail = steps[start:]
    if tail[0]['op'] != 'block_storage_writes' or any(s['op'] == 'reload' for s in tail):
        return
    for condition in conditions:
        absent = condition.get('negative_observation')
        if (absent is None or absent['source_step'] != last_procedure['source_step']
                or absent['property'] != 'count' or 'observed_scope' not in absent):
            continue
        value = absent['target_text']
        target = {'by': 'text', 'value': value}
        check = {'op': 'expect', 'target': target, 'property': 'count', 'value': 0,
                 'within': absent['observed_scope']}
        fills = [i for i, s in enumerate(tail)
                 if s['op'] == 'fill' and s['target'] != query and s['value'] == value]
        if not fills:
            continue
        after_input = tail[fills[-1] + 1:]
        submission = next((i for i, s in enumerate(after_input) if s['op'] in ('click', 'press')), None)
        if submission is None:
            continue
        after_submit = after_input[submission + 1:]
        query_step = {'op': 'fill', 'target': query, 'value': value}
        if check in after_submit and not any(s == query_step and check in after_submit[i + 1:]
                                             for i, s in enumerate(after_submit)):
            steps.extend((query_step, check))
            last_procedure['step_indices'].extend((len(steps) - 1, len(steps)))


def approved_prefills(description, procedures):
    matches = _PREFILL.findall(description)
    if len(matches) != 1:
        return []
    label = matches[0].strip(' "\'“”‘’')
    return [{'source_step': i, 'button': match['button'].strip(' "\'“”‘’'), 'label': label,
             'value': match['record'].strip(' "\'“”‘’')}
            for i, step in enumerate(procedures, 1) if (match := _ROW_ACTION.search(step))
            and re.search(rf'(?<!\w){re.escape(label)}(?!\w)', step[match.end():], re.I)]


def observes_prefill(obligation, steps):
    def is_input(target):
        label = target.get('value') if target.get('by') == 'label' else target.get('name')
        return isinstance(label,str) and label.rstrip(':').strip()==obligation['label']

    editing = observed = False
    for step in steps:
        target = step.get('target', {})
        if step['op']=='click' and target.get('value')=='button' and target.get('name')==obligation['button']:
            editing, observed = True, False
        elif step['op']=='fill' and is_input(target):
            return editing and observed
        elif step['op']=='expect' and editing and step['property']=='value' and is_input(target):
            observed = step.get('value')==obligation['value']
    return False


def observe_editor_button(description, procedure, obligation, steps):
    """Observe an explicitly approved editor button before attempting its approved click."""
    prefill = _PREFILL.search(description)
    declared = _EDITOR_BUTTON.match(description, prefill.end())
    final_click = _FINAL_CLICK.search(procedure.rstrip('.!。！'))
    if not declared or not final_click:
        return
    name = declared[1].strip(' "\'“”‘’')
    if name != final_click['button'].strip(' "\'“”‘’') or name == obligation['button']:
        return
    target = {'by': 'role', 'value': 'button', 'name': name}
    clicks = [i for i, step in enumerate(steps) if step['op'] == 'click'
              and {key: value for key, value in step['target'].items() if value is not None} == target
              and observes_prefill(obligation, steps[:i])]
    if len(clicks) != 1:
        raise ValueError('Click the approved editor button by its current name after observing and filling the field.')
    click = steps[clicks[0]]
    steps.insert(clicks[0], {**click, 'op': 'expect', 'property': 'present', 'value': True})


def current_button(name):
    return {'by': 'role', 'value': 'button', 'name': name}


def clicks_button(step, name):
    return step['op'] == 'click' and all(step['target'].get(key) == value
                                        for key, value in current_button(name).items())


def approved_button_names(description, initial_names):
    names = set(initial_names or [])
    names.update(match['name'][1:-1] for match in re.finditer(
        rf'(?P<name>{_NAME_LITERAL})\s*(?:button\b|버튼)', description, re.I))
    names.update(match['name'][1:-1] for match in _EXACT_BUTTON_NAME.finditer(description))
    return names


def explicit_button(text, names):
    match = (_BUTTON_PROCEDURE.fullmatch(text) or _CLICK_PROCEDURE.fullmatch(text)
             or re.fullmatch(r'(?P<label>.+?) 버튼 클릭[.。]?', text))
    if match:
        label = match['label'].strip(' "\'“”‘’')
        if label in names:
            return label
    return None


def approved_button_clicks(description, procedures, initial_names):
    """Bind standalone, exact button procedures to their approved blocks."""
    names = approved_button_names(description, initial_names)
    return {source: label for source, procedure in enumerate(procedures, 1)
            if (label := explicit_button(procedure.strip(), names))}


def approved_screen_actions(description, procedures, initial_names):
    """Extract only complete sequences with explicit controls, literals or reloads."""
    names = approved_button_names(description, initial_names)
    result = {}
    for source, text in enumerate(procedures, 1):
        text = _PUBLIC_CONTEXT.sub('', text.strip()).rstrip('.!。')
        actions = []
        for clause in _ORDERED_ACTION.split(text):
            name = explicit_button(clause, names)
            context = _CLICK_CONTEXT.search(clause) if name is None else None
            if context:
                name = explicit_button(clause[:context.start()], names)
            if name:
                action = {'op':'click','name':name}
                if context and context['state']:
                    if actions:
                        break
                    action['before'] = context['state']
                actions.append(action)
            elif _RELOAD_ACTION.fullmatch(clause):
                actions.append({'op':'reload'})
            elif match := _LITERAL_INPUT.fullmatch(clause) or _LOCAL_LITERAL_INPUT.fullmatch(clause):
                actions.append({'op':'fill','field':match['field'],'value':match['value'].strip(' "\'“”‘’')})
            elif match := _EMPTY_INPUT.fullmatch(clause) or _LOCAL_EMPTY_INPUT.fullmatch(clause):
                actions.append({'op':'fill','field':match['field'],'value':''})
            else:
                break
        else:
            if actions:
                result[source] = actions
    for transition in approved_editor_transitions(description, procedures):
        source = transition['source_step']
        opening = re.escape(transition['open'])
        if re.fullmatch(rf'{opening}(?: it| the selected (?:row|item|entry)) and save a different '
                        r'(?:name|title|value|label)[.!]?', procedures[source-1].strip(), re.I):
            result.setdefault(source, [
                {'op':'click','name':transition['open']},
                {'op':'fill','field':transition['field'],'nonblank':True},
                {'op':'click','name':transition['submit'],'current':True},
            ])
    fields = list(_LABEL_CONTROL.finditer(description))
    buttons = {match['button'] for match in _ADD_DECLARATION.finditer(description)}
    if len(fields) == len(buttons) == 1:
        already_linked = set(result)
        declaration = fields[0]
        field = declaration['name'].strip(' "\'“”‘’')
        subject = re.sub(r'\s+(?:input|field)$','',declaration['subject'],flags=re.I)
        records = record_buttons(description)
        for source, procedure in enumerate(procedures,1):
            if source in already_linked:
                continue
            text = _PUBLIC_OPEN.sub('', procedure.strip().rstrip('.!'))
            if match := re.fullmatch(rf'(?:attempt to )?(?:add|create) (?:a|an|one) (?P<blank>blank )?{re.escape(subject)}',text,re.I):
                fill = {'op':'fill','field':field}
                fill.update({'value':''} if match['blank'] else {'nonblank':True})
                result[source] = [fill,{'op':'click','name':next(iter(buttons))}]
            elif re.fullmatch(rf'delete the remaining {re.escape(subject)} and reload(?: the page)?(?: again)?',text,re.I):
                deletes = [button for button in records if button.casefold() == 'delete']
                if len(deletes) == 1:
                    result[source] = [{'op':'click','name':deletes[0],'current':True},{'op':'reload'}]
    return result


def screen_action_findings(approved, procedures):
    def matches_action(action, step):
        if action['op'] != step.get('op'):
            return False
        if action['op'] == 'click':
            target = step.get('target')
            return (isinstance(target,dict) and clicks_button(step, action['name'])
                    and (not action.get('current') or not target.get('bind')))
        if action['op'] == 'fill':
            value = step.get('value')
            return (isinstance(value,str) and (bool(value.strip()) if action.get('nonblank') else value == action['value'])
                    and (not action.get('editable') or step.get('target') == {'by':'input','value':'editable'}))
        return True

    findings = []
    for block in procedures:
        source = block['source_step']
        if type(source) is not int or source not in approved:
            continue
        expected = approved[source]
        steps = [step for step in block['steps'] if isinstance(step,dict)]
        actual = [step for step in steps if step.get('op') != 'expect']
        matches = len(expected) == len(actual) and all(matches_action(action,step) for action,step in zip(expected,actual))
        if not matches:
            findings.append({'source_step':source,'status':'contradictory',
                             'reason':f'Perform the approved actions once each in order: {expected}. '
                                      'Use screen observations between or after actions as approved.'})
        elif expected[0].get('before') and steps[0]['op'] != 'expect':
            findings.append({'source_step':source,'status':'missing',
                             'reason':f'Observe the approved starting state before clicking: {expected[0]["before"]}.'})
    return findings


def approved_public_button(scenario, initial_names):
    if scenario['kind'] != 'permission' or len(scenario['steps']) != 1:
        return None
    approval = _PUBLIC_BUTTON.fullmatch(scenario['expected'].strip())
    if approval:
        name = (approval['english'] or approval['korean']).strip(' "\'“”‘’')
        if name in (initial_names or ()):
            return name
    return None


def link_public_open(actions, scenario, button):
    if button and _PUBLIC_SCREEN_OPEN.fullmatch(scenario['steps'][0].strip()):
        actions.setdefault(1,[{'op':'click','name':button}])


def link_independent_input(actions, obligations, interface):
    """Require a name-independent lookup when one initial editable input is known."""
    if (len(obligations) != 1 or not interface or interface.get('truncated')
            or interface.get('discovery_errors_present')):
        return
    editables = [control for control in interface['controls'] if control['role'] in EDITABLE_ROLES]
    if len(editables) == 1:
        for sequence in actions.values():
            for action in sequence:
                if action['op']=='fill' and action['field']==obligations[0]['value']:
                    action['editable'] = True


def approved_initial_display(description):
    match = _INITIAL_DISPLAY.search(description) or _INITIAL_DISPLAY_EN.search(description)
    return match['label'][1:-1] if match else None


def require_initial_display(value, procedures):
    if not value:
        return
    steps = procedures[0]['steps']
    check = {'op': 'expect', 'target': {'by': 'text', 'value': value},
             'property': 'visible', 'value': True}
    first_action = next((i for i, step in enumerate(steps) if step['op'] != 'expect'), len(steps))
    if check not in steps[:first_action]:
        steps.insert(0, check)


def approved_editor_readback(description, scenario, clicks):
    """Recognize a save-and-return transition whose editor reads the current value."""
    if scenario['kind'] != 'normal' or len(scenario['steps']) < 3:
        return None
    opener, submit = clicks.get(1), clicks.get(len(scenario['steps']))
    if not submit:
        last = scenario['steps'][-1].strip()
        if match := _BUTTON_PROCEDURE.fullmatch(last) or _CLICK_PROCEDURE.fullmatch(last):
            name = match['label'].strip(' "\'“”‘’')
            if re.search(rf'(?<!\w){re.escape(name)}\s+(?:button\b|버튼)', scenario['expected'], re.I):
                submit = name
    if not opener or not submit or opener == submit:
        return None
    name = re.escape(opener)
    returns = re.search(rf'''(?:["'“‘]?{name}["'”’]?(?:을|를) 다시 표시|(?:show|display)s? ["'“‘]?{name}["'”’]? again)''',
                        description, re.I)
    prefill = re.search(r'현재 [^.!?。]{1,48}(?:으)?로 채워진다|\bprefills? [^.!?]{1,48} with the current\b',
                        description, re.I)
    return (opener, submit) if returns and prefill else None


def observe_editor_readback(description, scenario, procedures, buttons):
    """After saving, reopen an explicitly returning editor and read the same input."""
    if buttons is None:
        return
    opener, submit = buttons
    name = re.escape(opener)
    opening = procedures[0]['steps']
    finishing = procedures[-1]['steps']
    fills = [step for block in procedures[1:-1] for step in block['steps'] if step['op'] == 'fill']
    if (len(fills) != 1 or not isinstance(fills[0]['value'], str) or not fills[0]['value']
            or fills[0]['target'] != {'by': 'input', 'value': 'editable'}):
        raise ValueError('Use a single editable input for the approved value and its readback.')
    last_actions = [i for i, step in enumerate(finishing) if step['op'] != 'expect']
    if (not any(clicks_button(step, opener) for step in opening)
            or not last_actions or not clicks_button(finishing[last_actions[0]], submit)):
        return  # The separate procedure check reports the missing approved action.

    initial = approved_initial_display(description)
    disappears = re.search(rf'''["'“‘]?{name}["'”’]?(?:은|는|이|가) 사라진다''', description)
    for index, step in reversed(list(enumerate(opening))):
        if step['op'] != 'expect':
            break
        if (step['property'] == 'visible' and step['value'] is True and not step.get('within')
                and ((initial and initial not in scenario['expected']
                      and step['target'] == {'by': 'text', 'value': initial})
                     or (disappears and all(step['target'].get(key) == value
                                            for key, value in current_button(opener).items())))):
            opening.pop(index)
    input_lookup = {key:fills[0][key] for key in ('target','within') if key in fills[0]}
    if opening[-1]['op'] != 'expect':
        opening.append({'op': 'expect', **input_lookup, 'property': 'visible', 'value': True})

    opened = next(i for i, step in enumerate(opening) if clicks_button(step, opener))
    opener_action = {**opening[opened], 'target': current_button(opener)}
    submit_action = {**finishing[last_actions[0]], 'target': current_button(submit)}
    visible = {**submit_action, 'op': 'expect', 'property': 'visible', 'value': True}
    if (re.search(rf'(?<!\w){re.escape(submit)}\s+(?:버튼(?:이|가) 표시된다|button is (?:visible|shown))',
                  scenario['expected'], re.I) and visible not in opening[opened + 1:]):
        opening.append(visible)

    readback = {'op': 'expect', **input_lookup, 'property': 'value', 'value': fills[0]['value']}
    returned = {**opener_action, 'op': 'expect', 'property': 'visible', 'value': True}
    before_reopen = last_actions[1] if len(last_actions) > 1 else len(finishing)
    if len(last_actions) > 2 or (len(last_actions) == 2 and not clicks_button(finishing[before_reopen], opener)):
        raise ValueError('Complete the approved save, then reopen the editor and read the committed value.')
    if returned not in finishing[last_actions[0] + 1:before_reopen]:
        finishing.insert(before_reopen, returned)
        before_reopen += 1
    if len(last_actions) == 1:
        finishing.extend((opener_action, readback))
    elif readback not in finishing[before_reopen + 1:]:
        finishing.append(readback)


def record_buttons(description):
    declaration = _ROW_BUTTON.search(description) or _OWN_BUTTONS.search(description)
    if declaration is None:
        return []
    labels = [word.strip(' "\'“”‘’') for word in re.split(r'\s+and\s+', declaration[1])]
    return [label for label in labels if 0 < len(label) <= 500]


def approved_blank_submission(scenario, description, actions):
    """Recognize a complete empty submission with two explicit screen outcomes."""
    buttons = record_buttons(description)
    if (scenario.get('kind') != 'exception' or len(scenario['steps']) != 1 or not buttons
            or [step['op'] for step in actions] != ['fill', 'click'] or actions[0].get('value') != ''):
        return None
    clauses = re.split(r'\s+and\s+', scenario['expected'].strip(), flags=re.I)
    if len(clauses) != 2 or not re.fullmatch(r'no [\w-]+ is saved[.!]?', clauses[1], re.I):
        return None
    visible = explicit_visibility(clauses[0], scenario['steps'], description)
    if (visible is None or visible['after_reload'] or visible['within_roles']
            or actions[1]['name'] in buttons):
        return None
    return {'source_step': 1, 'submit': actions[1]['name'], 'message': visible['target_text'], 'record_button': buttons[0]}


def blank_submission_checks(obligation):
    return [
        {'op': 'expect', 'target': {'by': 'text', 'value': obligation['message']}, 'property': 'visible', 'value': True},
        {'op': 'expect', 'target': current_button(obligation['record_button']), 'property': 'count', 'value': 0},
    ]


def approved_public_creation(scenario, actions):
    """Bind an explicitly public create operation to the displayed submitted value."""
    if (scenario.get('kind') != 'permission' or len(scenario['steps']) != 1
            or [step['op'] for step in actions] != ['fill', 'click'] or not actions[0].get('nonblank')):
        return None
    procedure = scenario['steps'][0].strip().rstrip('.!')
    if not _PUBLIC_OPEN.match(procedure):
        return None
    create = re.fullmatch(r'(?:add|create) (?:a|an|one) ([\w-]+(?: [\w-]+){0,2})',
                          _PUBLIC_OPEN.sub('', procedure), re.I)
    if not create or not re.fullmatch(rf'The {re.escape(create[1])} is visible without entering credentials[.!]?',
                                      scenario['expected'].strip(), re.I):
        return None
    return {'source_step': 1, 'submit': actions[1]['name']}


def public_creation_checks(steps):
    value = next(step['value'] for step in steps if step['op'] == 'fill')
    return [{'op': 'expect', 'target': {'by': 'text', 'value': value}, 'property': 'visible', 'value': True}]


def submission_references(obligation, procedures, references, *, blank):
    source = obligation['source_step']
    steps = procedures[source - 1]['steps']
    actions = [index for index, step in enumerate(steps) if step['op'] != 'expect']
    if (len(actions) != 2 or steps[actions[0]]['op'] != 'fill'
            or not clicks_button(steps[actions[1]], obligation['submit'])):
        return []
    value = steps[actions[0]]['value']
    if (value != '' if blank else not isinstance(value, str) or not value.strip()):
        return []
    checks = blank_submission_checks(obligation) if blank else public_creation_checks(steps)
    after = {ref['step_index']: ref for ref in references
             if ref['source_step'] == source and ref['step_index'] - 1 > actions[1]}
    evidence = []
    for check in checks:
        ref = next((ref for index, ref in after.items() if steps[index - 1] == check), None)
        if ref is None:
            return []
        evidence.append(ref)
    return evidence


def procedure_findings(scenario, description, procedures, approved_clicks, control_names, ui_interface):
    """Check action placement and distinguish record observations from layout."""
    markers = record_buttons(description)
    records_not_layout = markers and not _LAYOUT_COUNT.search(description + ' ' + scenario['expected'])
    check_empty = (markers and scenario['kind'] == 'exception' and len(procedures) == 1
                   and _BLANK_SUBMISSION.search(scenario['steps'][0])
                   and _SAVED_RECORD_ABSENCE.search(scenario['expected'].strip()))
    complete_initial = (ui_interface is not None and not ui_interface.get('truncated')
                        and not ui_interface.get('discovery_errors_present'))
    roles = {item['role'] for item in ui_interface['controls']} if complete_initial else None
    initial_state = True
    findings = []
    for block in procedures:
        source = block['source_step']
        steps = block['steps']
        reason = []
        if (button := approved_clicks.get(source)) and not any(clicks_button(step, button) for step in steps):
            reason.append(f'Click the approved button {button!r} inside this procedure before observing its effects.')
        for step in steps:
            if step['op'] != 'expect':
                initial_state = False
                continue
            target = step['target']
            prop = step['property']
            if records_not_layout and prop == 'count' and target.get('by') == 'role' and target['value'] in _ITEM_ROLES:
                reason.append('Count actual records or their approved per-record buttons. Do not count list/table containers.')
            if initial_state and roles is not None and control_names and prop == 'accessible_name':
                candidates = EDITABLE_ROLES if target['by'] == 'input' else (target['value'],)
                if not roles.intersection(candidates):
                    reason.append('The input is absent from the initial interface. Observe its name after the action that reveals it.')
        if check_empty:
            fills = [i for i, step in enumerate(steps) if step['op'] == 'fill' and step['value'] == '']
            clicks = [i for i, step in enumerate(steps) if step['op'] == 'click']
            if not fills or not clicks or fills[-1] >= clicks[-1] or not any(
                step['op'] == 'expect' and step['property'] == 'count' and step['value'] == 0
                and not step.get('within') and not step.get('has')
                and step['target'].get('by') == 'role' and step['target'].get('value') == 'button'
                and step['target'].get('name') in markers and not step['target'].get('bind')
                for step in steps[clicks[-1] + 1:]
            ):
                reason.append('Fill an explicit empty string, submit it, and count zero approved per-record buttons afterward.')
        if reason:
            findings.append({'source_step': source, 'status': 'missing', 'reason': ' '.join(dict.fromkeys(reason))})
    return findings


def approved_editor_transitions(description, procedures):
    """Link a declared edit-to-submit transition to an explicit edit-and-save procedure."""
    return [{'source_step': index, 'open': match['open'], 'submit': match['submit'].strip(' "\'“”‘’'),
             'field': match['field'].strip(' "\'“”‘’')}
            for match in _EDIT_TRANSITION.finditer(description)
            for index, step in enumerate(procedures, 1)
            if re.match(rf'^{re.escape(match["open"])}\b[^.!?]*\band save\b', step, re.I)]


def observe_editor_transition(obligation, steps):
    opens = [index for index, step in enumerate(steps) if clicks_button(step, obligation['open'])]
    submits = [index for index, step in enumerate(steps) if clicks_button(step, obligation['submit'])]
    if len(opens) != 1 or len(submits) != 1 or not any(
        step['op'] == 'fill' for step in steps[opens[0] + 1:submits[0]]
    ):
        raise ValueError('Open the approved editor, enter the replacement, and click its approved submission button.')
    if steps[submits[0]]['target'].get('bind') is not None:
        raise ValueError('Find the editor submission button by its current name.')
    submit = steps[submits[0]]
    check = {**submit, 'op': 'expect', 'property': 'present', 'value': True}
    steps.insert(opens[0] + 1, check)


def approved_edit_checkpoints(description, expected, actions, transitions):
    """Bind the phases only when the complete approved outcome has known checkpoints."""
    if len(transitions) != 1 or not re.search(r'\bSaving replaces (?:that|the selected)\b',description,re.I):
        return None
    edit = transitions[0]
    source = edit['source_step']
    create, replace, reload = (actions.get(i, []) for i in (source-1,source,source+1))
    if ([step['op'] for step in create] != ['fill','click']
            or [step['op'] for step in replace] != ['click','fill','click']
            or [step['op'] for step in reload] != ['reload']
            or replace[0].get('before')
            or create[0]['field'] != edit['field'] or replace[1]['field'] != edit['field']):
        return None
    outcomes = re.split(r'[.!?;]\s+|,\s*(?:and\s+)?',expected.strip().rstrip('.!?'))
    if (len(outcomes) not in (2,3) or not re.fullmatch(
            r'the original (?:name|title|value|label) (?:appears|is visible) after creation',outcomes[0],re.I)
            or not re.fullmatch(r'the replacement survives (?:a |the )?(?:reload|refresh)',outcomes[1],re.I)
            or len(outcomes)==3 and not _EMPTY_AFTER_RELOAD.fullmatch(outcomes[2])):
        return None
    buttons = record_buttons(description)
    result = {'create':source-1,'edit':source,'reload':source+1,'buttons':buttons}
    if len(outcomes) == 3:
        delete = actions.get(source+2, [])
        if ([step['op'] for step in delete] != ['click','reload'] or delete[0]['name'] not in buttons
                or delete[0].get('before')):
            return None
        result['delete'] = source+2
    return result


def observe_persisted_replacement(description, approved_steps, procedures, transitions, creation_visible=False,
                                  checkpoints=None):
    """Read both sides of a replacement after the approved standalone reload."""
    if len(transitions) != 1 or not re.search(r'\bSaving replaces (?:that|the selected)\b', description, re.I):
        return
    source = transitions[0]['source_step']
    if source < 2 or source >= len(procedures) or not re.fullmatch(
        r'(?:reload|refresh)(?: the page)?[.!]?', approved_steps[source].strip(), re.I
    ):
        return
    earlier = procedures[:source - 1]
    previous = [step for block in earlier for step in block['steps']]
    edit = procedures[source - 1]['steps']
    reload_steps = procedures[source]['steps']
    original = [step for step in previous if step['op'] == 'fill']
    replacement = [step for step in edit if step['op'] == 'fill']
    if (len(original) != 1 or len(replacement) != 1
            or not isinstance(original[0]['value'], str) or not original[0]['value']
            or not isinstance(replacement[0]['value'], str) or not replacement[0]['value']
            or original[0]['value'].split() == replacement[0]['value'].split()):
        raise ValueError('Use a distinct original and replacement text in the approved create and edit procedures.')
    old = {'by': 'text', 'value': original[0]['value']}
    new = {'by': 'text', 'value': replacement[0]['value']}
    visible = {'op': 'expect', 'target': old, 'property': 'visible', 'value': True}
    after_create = previous[previous.index(original[0]) + 1:]
    after_reload = [i for i, step in enumerate(reload_steps) if step['op'] != 'expect']
    if checkpoints:
        block = procedures[checkpoints['create']-1]['steps']
        create = max(i for i,step in enumerate(block) if step['op']=='click')
        markers = [{'op':'expect','target':current_button(name),'property':'present','value':True}
                   for name in checkpoints['buttons']]
        block[create+1:create+1] = [check for check in markers if check not in block[create+1:]]
        fill = next(i for i,step in enumerate(edit) if step is replacement[0])
        lookup = {key:replacement[0][key] for key in ('target','within') if key in replacement[0]}
        prefill = {'op':'expect',**lookup,'property':'value','value':original[0]['value']}
        if prefill not in edit[:fill]:
            edit.insert(fill,prefill)
        creation_visible = True
    if creation_visible and not any(step['op']=='reload' for step in after_create):
        block = next(item['steps'] for item in earlier if any(step is original[0] for step in item['steps']))
        fills = next(i for i,step in enumerate(block) if step is original[0])
        if any(step['op']=='click' for step in block[fills+1:]) and visible not in block[fills+1:]:
            block.append(visible)
            after_create.append(visible)
    if (visible not in after_create or not any(step['op'] == 'click' for step in after_create[:after_create.index(visible)])
            or len(after_reload) != 1 or reload_steps[after_reload[0]]['op'] != 'reload'):
        raise ValueError('Observe the original after creation and actually reload in the approved reload procedure.')
    if creation_visible:
        submit = next(i for i,s in enumerate(edit) if clicks_button(s,transitions[0]['submit']))
        if any(step.get('target')==old and (
                step['property']=='visible' and step['value'] is False
                or step['property']=='count' and step['value']==0)
               for step in edit[:submit] if step['op']=='expect'):
            raise ValueError('Observe original text absence after clicking the approved save button, not in between_actions.')
        absent = {'op':'expect','target':old,'property':'count','value':0}
        checks = [{**visible,'target':new},absent] if checkpoints else [absent]
        edit.extend(check for check in checks if check not in edit[submit+1:])
    tail = reload_steps[after_reload[0] + 1:]
    for check in ({**visible, 'target': new}, {'op': 'expect', 'target': old, 'property': 'count', 'value': 0}):
        if check not in tail:
            reload_steps.append(check)
    if checkpoints and 'delete' in checkpoints:
        deletion = procedures[checkpoints['delete']-1]['steps']
        action = next(step for step in deletion if step['op']=='click')
        deletion.extend([
            {'op':'expect','target':action['target'],'property':'count','value':0},
            {'op':'expect','target':new,'property':'count','value':0},
        ])


def retained_display(text, procedures, description):
    initial = _INITIAL_DISPLAY.search(description)
    retained = _RETAINED_DISPLAY.search(text)
    submit = _BUTTON_PROCEDURE.fullmatch(procedures[-1].strip())
    if (initial and retained and submit and initial['label'][1:-1] == retained['label']
            and len(retained['label']) <= 500
            and any(re.search(r'(?:비운다|비워 둔다)[.!。]?$', step) for step in procedures[:-1])):
        return {'source_step': len(procedures), 'target_text': retained['label'],
                'submit': submit['label'].strip(' "\'“”‘’')}
    return None


def approved_retained_edit(scenario, description, actions):
    """Recognize a complete invalid edit with an approved retained value and message."""
    if scenario.get('kind') != 'exception' or len(scenario['steps']) != 3:
        return None
    open_editor, clear, submit = (actions.get(source, []) for source in (1, 2, 3))
    if ([step['op'] for step in open_editor + clear + submit] != ['click','fill','click']
            or not all(len(sequence) == 1 for sequence in (open_editor, clear, submit))
            or clear[0].get('value') != '' or open_editor[0].get('before') or submit[0].get('before')
            or open_editor[0]['name'] == submit[0]['name']):
        return None
    text = scenario['expected'].strip()
    retained = retained_display(text, scenario['steps'], description)
    outcome = re.fullmatch(r'(?P<message>.+?)(?:\s+문구)?(?:이|가) 표시되며 '
                           r'확정된 [^.!?,]+?(?:과|와) 편집 상태가 유지된다[.!。]?', text)
    if retained is None or outcome is None or retained['submit'] != submit[0]['name']:
        return None
    message = outcome['message'].strip()
    if re.fullmatch(_NAME_LITERAL, message):
        message = message[1:-1]
    if not 0 < len(message) <= 500 or message not in [m[0][1:-1] for m in re.finditer(_NAME_LITERAL, description)]:
        return None
    return {**retained, 'message': message}


def retained_edit_checks(obligation, field):
    return [
        {'op':'expect','target':{'by':'text','value':obligation['message']},'property':'visible','value':True},
        {'op':'expect','target':{'by':'text','value':obligation['target_text']},'property':'count','value':1},
        {'op':'expect',**field,'property':'visible','value':True},
    ]


def observe_retained_edit(obligation, procedures):
    opening, clearing, submission = (block['steps'] for block in procedures)
    fill = next(step for step in clearing if step['op']=='fill')
    field = {key:fill[key] for key in ('target','within') if fill.get(key) is not None}
    require_initial_display(obligation['target_text'], procedures)
    opening.append({'op':'expect',**field,'property':'visible','value':True})
    clearing.append({'op':'expect',**field,'property':'value','value':''})
    submission.extend(retained_edit_checks(obligation, field))


def retained_edit_references(obligation, procedures, references):
    _, clearing, submission = (block['steps'] for block in procedures)
    fills = [step for step in clearing if step['op']=='fill' and step['value']=='']
    actions = [i for i, step in enumerate(submission) if step['op']!='expect']
    if len(fills) != 1 or len(actions) != 1 or not clicks_button(submission[actions[0]], obligation['submit']):
        return []
    fill = fills[0]
    field = {key:fill[key] for key in ('target','within') if fill.get(key) is not None}
    after = {ref['step_index']:ref for ref in references
             if ref['source_step']==obligation['source_step'] and ref['step_index']-1>actions[0]}
    evidence = []
    for check in retained_edit_checks(obligation, field):
        matched = next((ref for index, ref in after.items() if submission[index-1]==check), None)
        if matched is None:
            return []
        evidence.append(matched)
    return evidence


def observe_retained_display(obligation, procedures):
    source = obligation['source_step']
    steps = procedures[source - 1]['steps']
    prior_actions = [step for block in procedures[:source - 1] for step in block['steps'] if step['op'] != 'expect']
    actions = [step for step in steps if step['op'] != 'expect']
    if (not prior_actions or prior_actions[-1]['op'] != 'fill' or prior_actions[-1]['value'] != ''
            or len(actions) != 1 or not clicks_button(actions[0], obligation['submit'])):
        raise ValueError('Clear the approved input, then click the approved submission button before observing retained state.')
    target = {'by': 'text', 'value': obligation['target_text']}
    baseline = {'op': 'expect', 'target': target, 'property': 'visible', 'value': True}
    check = {'op': 'expect', 'target': target, 'property': 'count', 'value': 1}
    if baseline not in procedures[0]['steps'][:1]:
        procedures[0]['steps'].insert(0, baseline)
    if check not in steps[steps.index(actions[0]) + 1:]:
        steps.append(check)


def observes_retained_display(obligation, procedures, references):
    source = obligation['source_step']
    steps = procedures[source - 1]['steps']
    target = {'by': 'text', 'value': obligation['target_text']}
    return any(
        ref['source_step'] == source and (step := steps[ref['step_index'] - 1])['op'] == 'expect'
        and step['target'] == target and not step.get('within') and step['property'] == 'count' and step['value'] == 1
        and any(clicks_button(action, obligation['submit']) for action in steps[:ref['step_index'] - 1])
        for ref in references
    )


def empty_collection(text, approved_steps, description):
    condition = text.rstrip('.!。！')
    match = _EMPTY.fullmatch(condition)
    if match is None:
        # A separate positive outcome may share the same sentence.
        clause = re.split(r'\s+and\s+', condition, flags=re.I)[-1]
        match = _EMPTY_REGION.fullmatch(clause)
    if match is None:
        return None
    region = match['region'].lower()
    markers = record_buttons(description)
    obligation = {'within_roles': list(_REGIONS[region]), 'source_step': len(approved_steps), 'row_buttons': markers}
    click = _FINAL_CLICK.search(approved_steps[-1].rstrip('.!。！'))
    button = click['button'].strip(' "\'“”‘’') if click else ''
    if re.fullmatch(r'[\w-]+(?: [\w-]+)?', button) and re.search(
            rf'(?<!\w){re.escape(button)} button\b', description, re.I):
        obligation['after_click'] = button
    return obligation


def replacement_observations(text, screen_actions):
    """Ground both names and the checkpoint in a fully recognized sequence."""
    updates = [(source, actions[0]) for source, actions in screen_actions.items()
               if len(actions) == 2 and actions[0]['op'] == 'fill' and 'value' in actions[0]
               and actions[1]['op'] == 'click']
    if len(updates) != 2:
        return []
    (_, original), (saved, replacement) = updates
    old, new = original['value'], replacement['value']
    if original['field'] != replacement['field'] or not old or not new or old.split() == new.split():
        return []
    old_pattern, new_pattern = (rf'["“‘\x27]?{re.escape(value)}["”’\x27]?' for value in (old, new))
    condition = text.rstrip('.!。！')
    source, reload = saved, False
    if not re.fullmatch(rf'{new_pattern} replaces {old_pattern} after saving', condition, re.I):
        match = re.fullmatch(
            rf'{new_pattern} is visible and {old_pattern} is absent after (?:the )?'
            r'(?:(?P<ordinal>first|second|third) )?(?:reload|refresh)', condition, re.I)
        if not match:
            return []
        reloads = [pos for pos, actions in screen_actions.items() for action in actions if action['op']=='reload']
        ordinal = (match['ordinal'] or '').lower()
        offset = {'first':0, 'second':1, 'third':2}.get(ordinal, 0)
        if (not ordinal and len(reloads) != 1) or offset >= len(reloads) or reloads[offset] <= saved:
            return []
        source, reload = reloads[offset], True
    return [{'target_text': value, 'property': prop, 'value': expected, 'within_roles': [],
             'source_step': source, 'after_reload': reload, 'previous_visibility_steps': []}
            for value,prop,expected in ((new,'visible',True),(old,'count',0))]


def empty_records_after_reload(text, approved_steps, description):
    """Use an explicitly per-record action as a witness for an empty collection."""
    if not _EMPTY_AFTER_RELOAD.search(text) or not _RELOAD_STEP.search(approved_steps[-1]):
        return None
    markers = record_buttons(description)
    if markers:
        return {'source_step':len(approved_steps),'buttons':markers}
    return None


def observes_empty_records(obligation, procedures, references):
    return bool(empty_record_references(obligation, procedures, references))


def empty_record_references(obligation, procedures, references):
    """Identify the two observations that demonstrate the approved empty collection."""
    source = obligation['source_step']
    steps = procedures[source - 1]['steps']
    for ref in references:
        if ref['source_step'] != source:
            continue
        index = ref['step_index'] - 1
        check = steps[index]
        if (check['op'] != 'expect' or check['property'] != 'count' or check['value'] != 0
                or check.get('within') or check.get('has')):
            continue
        locator = check['target']
        if (locator.get('by') != 'role' or locator.get('value') != 'button'
                or locator.get('name') not in obligation['buttons'] or locator.get('bind')):
            continue
        before = steps[:index]
        reload = max((i for i, step in enumerate(before) if step['op'] == 'reload'), default=-1)
        if reload < 0 or any(step['op'] != 'expect' for step in steps[reload + 1:index]):
            continue
        earlier = [step for block in procedures[:source - 1] for step in block['steps']] + before[:reload]
        markers = [i for i, step in enumerate(earlier)
                   if step['op'] == 'click' and step['target'].get('by') == 'role'
               and step['target'].get('value') == 'button' and step['target'].get('name') == locator['name']
               and not step['target'].get('bind')]
        if not markers:
            continue
        active_record = next((step['target'] for step in reversed(earlier[:markers[-1]])
                              if step['op']=='expect' and step['property']=='visible' and step['value'] is True
                              and step['target'].get('by')=='text' and any(
                                  op['op']=='fill' and op['value']==step['target']['value'] for op in earlier[:markers[-1]])), None)
        if active_record is not None:
            for row in references:
                if row['source_step']!=source or row['step_index']-1<=reload:
                    continue
                step = steps[row['step_index']-1]
                if (step['op']=='expect' and step['property']=='count' and step['value']==0
                        and step['target']==active_record and not step.get('within')):
                    return [ref,row]
    return []


def explicit_visibility(text, approved_steps, description, screen_actions=None):
    event = re.fullmatch(r'After (?:clicking (?P<button>[^,;!?]+)|the (?P<ordinal>first|second|third) click),'
                         r'\s*(?P<result>.+)', text.strip(), re.I)
    if event:
        approved = screen_actions or {}
        clicks = [(source,index) for source, actions in sorted(approved.items())
                  for index,step in enumerate(actions) if step['op']=='click']
        if event['ordinal']:
            ordinal = ('first','second','third').index(event['ordinal'].lower())
            if len(approved) != len(approved_steps) or ordinal >= len(clicks):
                return None
            clicks = [clicks[ordinal]]
        else:
            label = event['button'].strip(' "\'“”‘’')
            clicks = [(source,index) for source,index in clicks if approved[source][index]['name']==label]
        if len(clicks) != 1:
            return None
        source, index = clicks[0]
        if index != len(approved[source])-1:
            return None
        output = explicit_visibility(event['result'], [approved_steps[source-1]], description)
        if output is None or output['after_reload']:
            return None
        return {**output,'source_step':source,'after_button':approved[source][index]['name']}
    saved = _SAVED_DISPLAY.search(text)
    submit = _BUTTON_PROCEDURE.fullmatch(approved_steps[-1].strip())
    if saved and len(saved['label']) <= 500 and submit:
        return {'target_text': saved['label'], 'property': 'visible', 'value': True,
                'within_roles': [], 'source_step': len(approved_steps), 'after_reload': False,
                'previous_visibility_steps': [], 'after_button': submit['label'].strip(' "\'“”‘’')}
    match = _VISIBLE.fullmatch(text.rstrip('.!。！'))
    if match is None:
        return None
    literal = match['subject'].strip(' \t"\'“”‘’')
    after_reload = bool(match['event'])
    sources = approved_steps if after_reload else [description]
    prefix = r'(?<!\w)' if after_reload else r'\b(?:shows?|displays?)\s+(?:the (?:visible )?message\s+)?["“\']?'
    if not 0 < len(literal) <= 500 or not any(
        re.search(rf'{prefix}{re.escape(literal)}(?!\w)', source, re.I) for source in sources
    ):
        return None
    steps = [i for i, step in enumerate(approved_steps, 1) if _RELOAD_STEP.search(step)] if after_reload else [len(approved_steps)]
    if len(steps) != 1:
        return None
    return {'target_text': literal, 'property': 'visible', 'value': True,
            'within_roles': list(_REGIONS.get((match['region'] or '').lower(), ())),
            'source_step': steps[0], 'after_reload': after_reload, 'previous_visibility_steps': []}


def observes_empty_collection(obligation, step):
    region = step.get('within') or {}
    role = region.get('value')
    item = step.get('target') or {}
    marker = step.get('has') or {}
    if (step['op'] != 'expect' or step['property'] != 'count' or type(step.get('value')) is not int or step['value'] != 0
            or not scope_matches(obligation, region) or item.get('by') != 'role'
            or item.get('value') not in _ITEM_ROLES[role] or item.get('name') is not None):
        return False
    if obligation['row_buttons']:
        return marker.get('by') == 'role' and marker.get('value') == 'button' and marker.get('name') in obligation['row_buttons']
    if role in _DATA_CELL:
        return marker == {'by':'role','value':_DATA_CELL[role]}
    return not marker


def observes_empty_after_action(obligation, steps, index):
    observation = steps[index]
    last_action = max((i for i, step in enumerate(steps) if step['op'] != 'expect'), default=-1)
    if index <= last_action or not observes_empty_collection(obligation, observation):
        return False
    button = obligation.get('after_click')
    if button and not any(step['op'] == 'click' and step['target'].get('value') == 'button'
                          and step['target'].get('name') == button for step in steps[:index]):
        return False
    region = observation['within']
    region_names = (None, region.get('name'), obligation.get('observed_label'))
    return not any(step['property'] == 'count' and step.get('value') == 0 and not step.get('within')
                   and step['target']['by'] == 'role' and step['target'].get('value') == region['value']
                   and step['target'].get('name') in region_names for step in steps[last_action+1:])


def role_schema(roles, names=None, allow_name=False):
    properties = {'by': {'type': 'string', 'const': 'role'}, 'value': {'type': 'string', 'enum': list(roles)}}
    required = list(properties)
    if names is not None:
        properties['name'] = {'type': 'string', 'enum': names}
        required.append('name')
    elif allow_name:
        properties['name'] = {'type': 'string', 'minLength': 1, 'maxLength': 500}
    return {'type': 'object', 'properties': properties, 'required': required, 'additionalProperties': False}


def scope_matches(obligation, within):
    scope = obligation.get('observed_scope')
    if scope is not None:
        return {key: value for key,value in within.items() if value is not None} == scope
    roles = obligation['within_roles']
    return within.get('value') in roles if roles else not within


def collection_observation_schema(obligation):
    scope = obligation.get('observed_scope')
    regions = obligation['within_roles']
    variants = []
    for region in (scope['value'],) if scope else regions:
        properties = {'op': {'type':'string','const':'expect'}, 'property': {'type':'string','const':'count'},
            'value': {'type':'integer','const':0}, 'within': role_schema((region,), allow_name=scope is None),
            'target': role_schema(_ITEM_ROLES[region])}
        if obligation['row_buttons']:
            properties['has'] = role_schema(('button',), obligation['row_buttons'])
        elif region in _DATA_CELL:
            properties['has'] = role_schema((_DATA_CELL[region],))
        variants.append({'type':'object','properties':properties,'required':list(properties),'additionalProperties':False})
    return variants[0] if len(variants)==1 else {'anyOf': variants}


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
    return text_observation_schema(item if negative else {**item, 'property': 'visible', 'value': True})


def text_observation_schema(item):
    value = item['value']
    properties = {
        'op': {'type': 'string', 'const': 'expect'},
        'property': {'type': 'string', 'const': item['property']},
        'value': {'type': 'boolean' if type(value) is bool else 'integer', 'const': value},
        'target': {'type': 'object', 'properties': {'by': {'type': 'string', 'const': 'text'},
                   'value': {'type': 'string', 'const': item['target_text']}},
                   'required': ['by', 'value'], 'additionalProperties': False},
    }
    if item['within_roles']:
        scope = item.get('observed_scope')
        properties['within'] = role_schema((scope['value'],) if scope else item['within_roles'], allow_name=scope is None)
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


def premature_visibility(obligation, procedures):
    source = obligation.get('source_step')
    button = obligation.get('after_button')
    if not source or not button:
        return False
    for step in procedures[source - 1]['steps']:
        if clicks_button(step, button):
            break
        if (step['op'] == 'expect' and step['property'] == 'visible' and step['value'] is True
                and step['target'] == {'by':'text','value':obligation['target_text']}):
            return True
    return False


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
        within = lookup(step, 'within')
        if not scope_matches(obligation, within):
            continue
        required_step = obligation['source_step']
        if required_step is not None:
            if source != required_step:
                continue
            if button := obligation.get('after_button'):
                previous_action = next((s for s in reversed(block[:index - 1]) if s['op'] != 'expect'), None)
                if previous_action is None or not clicks_button(previous_action, button):
                    continue
            elif any(s['op'] != 'expect' for s in block[index:]):
                continue
        preceding = [(pos, operation) for pos, procedure in enumerate(procedures[:source], 1)
                     for operation in (procedure['steps'] if pos < source else block[:index - 1])]
        if obligation['after_reload'] and not any(s['op'] == 'reload' and (required_step is None or pos==source)
                                                  for pos, s in preceding):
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


def reversed_responses(step):
    """Recognize an explicit reversal between two responses within one procedure."""
    return bool(re.search(
        r'(?:(?:두\s*번째|나중|최신)\s*(?:조회|요청)?(?:의\s*)?\s*응답.{0,12}먼저|'
        r'(?:첫\s*번째|이전)\s*(?:조회|요청)?(?:의\s*)?\s*응답.{0,12}(?:나중|뒤늦)|'
        r'out.of.order responses?|responses? out.of.order|'
        r'(?:second|later|newer) response (?:arrives?|returns?|completes?) first)', step, re.I))


def earlier_response_outcome(step):
    """Read an explicit success/failure attached to the earlier response, within its clause."""
    references=r'(?:첫\s*번째|최초|이전|앞선)\s*(?:요청|응답)|\b(?:first|earlier|older)\s+(?:request|response)\b'
    boundary=r'[.,;!?。]|(?:두\s*번째|최신|다음)\s*(?:응답|요청)|\b(?:second|later|newer)\s+(?:response|request)\b'
    outcomes=set()
    for match in re.finditer(references,step,re.I):
        clause=re.split(boundary,step[match.end():],maxsplit=1,flags=re.I)[0]
        if re.search(r"\b(?:not|never|without|if|unless)\b|n't\b|않|아니|없이|거부하지|(?:하|되)면",clause,re.I):
            continue
        for kind,pattern in [('earlier_error',r'실패|오류|\b(?:fails?|failed|failure|error)\b'),
                             ('earlier_success',r'성공|\b(?:succeeds?|succeeded|success|successfully)\b')]:
            if re.search(pattern,clause,re.I):
                outcomes.add(kind)
    return outcomes.pop() if len(outcomes)==1 else None


def approved_display_phrases(text):
    """Candidate verbatim spans for a short visible label, retaining original spacing."""
    words=list(re.finditer(r"[^\s,;.!?。！？“”\"()]+",text))
    phrases={}
    for i,first in enumerate(words):
        for last in words[i:i+6]:
            phrase=text[first.start():last.end()]
            if len(phrase)>80 or re.search(r'[,;.!?。！？]',phrase):
                break
            phrases[phrase]=None
            if len(phrases)>=256:
                return list(phrases)
    return list(phrases)
