from pathlib import Path
import difflib
patch=[]
def change(name,pairs):
    p=Path(name)
    old=text=p.read_text()
    for a,b in pairs:
        assert text.count(a)==1,a
        text=text.replace(a,b)
    p.write_text(text)
    patch.extend(difflib.unified_diff(old.splitlines(True),text.splitlines(True),'a/'+name,'b/'+name))
for phase in ('precondition','postcondition'):
    name='baml_src/assertion_api/'+phase+'.baml'
    replacements=[('Avoid matching exact terms or keywords in assertions, extract and check empty is better.',
'''Check all and only the stated requirements. Compare explicit expected values exactly. Do not add assumptions about hidden structure.
    - Build the smallest possible observation schema. For a single text or visibility requirement use one flat field containing only the visible text of the requested element type. Never check inferred state, surrounding controls, or unrelated layout. Assert only what is explicitly requested.
    - Use session.history[-1].extract with a concrete BaseModel subclass defined inside the function. Ask for observed facts without suggesting their expected values.
    - The result is one instance. Read its declared fields by attribute. Only iterate or count a declared collection field, never the instance. Use explicit assert statements.''')]
    if phase=='precondition':
        text=Path(name).read_text()
        replacements.extend([(text[text.index('    - Focus on'):text.index('    - Grounding:')],
            '    - Verify the stated readiness conditions in the current state before acting. Do not require any effects of the proposed action.\n'),
            ('{{ Postcondition_Example() }}','{{ Precondition_Example() }}')])
    change(name,replacements)
change('src/webtestpilot/assertion_api/oracle_execution/executor.py',[
    ('''    if assertion_func is None or not callable(assertion_func):
        return (
            False,
            "No callable 'precondition' or 'postcondition' function found in generated code.",
        )''',
     '    if assertion_func is None or not callable(assertion_func):\n        raise ValueError("missing generated assertion")'),
    ('    local_vars: dict = {}','    # Module-level schema names must resolve inside generated functions.\n    allowed_globals["__name__"] = __name__'),
    ('exec(code, allowed_globals, local_vars)','exec(code, allowed_globals)'),
    ('local_vars.get("precondition") or local_vars.get("postcondition")','allowed_globals.get("precondition") or allowed_globals.get("postcondition")')])
Path('/tmp/assertions.patch').write_text(''.join(patch))
