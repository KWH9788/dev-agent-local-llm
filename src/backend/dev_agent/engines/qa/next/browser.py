from .bridge import start, emit

gateway = start()
import os, json, logging, base64, sys
from dataclasses import replace
from playwright.sync_api import sync_playwright
from webtestpilot import Config, Session, Step
from baml_py import ClientRegistry

logging.disable(logging.CRITICAL)


code = ClientRegistry()
code.add_llm_client(
    "Generator",
    "openai-generic",
    dict(
        base_url=gateway + "gen",
        api_key="local-only",
        model=os.environ["OPENAI_MODEL_NAME"],
        temperature=0.0,
    ),
)
code.set_primary("Generator")
c = ClientRegistry()
c.set_primary("GPT")
cfg = replace(
    Config.load(None),
    mode="som",
    ui_locator=c,
    assertion_generation=code,
    assertion_api=c,
    action_proposer=c,
    page_reidentification=c,
)
from webtestpilot.assertion_api import oracle_inference as oi
import ast


def normalize_code(code):
    raw = code.strip()
    fenced = raw.startswith("```python") and raw.endswith("```")
    body = raw[9:-3].strip() if fenced else raw
    try:
        tree = ast.parse(body)
    except SyntaxError:
        return code
    changed = False
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        stores = [
            x.id
            for x in ast.walk(fn)
            if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)
        ]
        schemas = {
            c.name: {
                x.target.id
                for x in c.body
                if isinstance(x, ast.AnnAssign) and isinstance(x.target, ast.Name)
            }
            for c in fn.body
            if isinstance(c, ast.ClassDef)
            and any(isinstance(b, ast.Name) and b.id == "BaseModel" for b in c.bases)
        }
        records = {}
        for node in fn.body:
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
            ):
                name = node.targets[0].id
                call = node.value
                if (
                    stores.count(name) == 1
                    and isinstance(call, ast.Call)
                    and ast.unparse(call.func) == "session.history[-1].extract"
                ):
                    for k in call.keywords:
                        if k.arg == "schema":
                            records[name] = schemas.get(ast.unparse(k.value), set())
            if (
                isinstance(node, ast.For)
                and isinstance(node.iter, ast.Name)
                and isinstance(node.target, ast.Name)
            ):
                fields = records.get(node.iter.id, set())
                if any(
                    isinstance(x, ast.Attribute)
                    and isinstance(x.value, ast.Name)
                    and x.value.id == node.target.id
                    and x.attr in fields
                    for x in ast.walk(node)
                ):
                    node.iter = ast.Tuple(elts=[node.iter], ctx=ast.Load())
                    changed = True
    if not changed:
        return code
    out = ast.unparse(tree)
    return "```python\n" + out + "\n```" if fenced else out


orig = oi.execute


def record(code, session):

    fixed = normalize_code(code)
    if fixed != code:
        session.trace.append(dict(repaired=fixed))
    return orig(fixed, session)


oi.execute = record
import urllib.request, re
import webtestpilot.main as engine


from .policy import request_payload


def ask(role, instruction, data):
    payload = request_payload(role, instruction, data)
    payload["model"] = os.environ["OPENAI_MODEL_NAME"]
    req = urllib.request.Request(
        gateway + role + "/chat/completions",
        json.dumps(payload).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=960) as res:
        return json.loads(json.load(res)["choices"][0]["message"]["content"])


def norm(x):
    return " ".join(x.casefold().split())


def guarded_click(session, action):
    p = session.page
    nodes = p.locator(
        "a[href],button,input[type=submit],input[type=button],[role=button],[role=link],[role=tab],.tabs .tab[data-tab]:not([role])"
    )
    matches = nodes.evaluate_all(
        """els=>els.map((e,i)=>({i,role:e.getAttribute('role')||(e.tagName==='A'?'link':e.matches('.tabs .tab[data-tab]')?'control':'button'),name:e.getAttribute('aria-label')||e.innerText||e.value||'',context:e.closest('details,fieldset,section,tr,nav')?.innerText?.slice(0,250)||'',visible:e.checkVisibility({visibilityProperty:true,opacityProperty:true})&&!!e.getClientRects().length})).filter(x=>x.visible)"""
    )
    label = norm(browser_action(action)[1]).strip("'\"")
    options = [x for x in matches if norm(x["name"]) == label]
    plan = dict(label=label, context="")
    if not options:
        description = described_control(label)
        caption = caption_target(label, matches)
        if caption:
            label = norm(caption["name"])
            options = [caption]
        elif description:
            label, role = description
            options = [x for x in matches if x["role"] == role and norm(x["name"]) == label]
        else:
            plan = ask("click", 'Return {"label":string,"context":string} using only explicit substrings of the instruction for the exact control and its parent caption.', action)
            context = norm(plan.get("context", ""))
            candidate = norm(plan.get("label", ""))
            if not context or context not in label or not candidate or candidate not in label or candidate == context:
                raise ValueError("unverified label")
            label = candidate
            options = [x for x in matches if norm(x["name"]) == label and context in norm(x["context"])]
    session.trace.append(dict(plan=plan, options=options))
    if len(options) != 1:
        raise ValueError("ambiguous or missing control")
    target = nodes.nth(options[0]["i"]).element_handle()
    observed = []
    p.expose_function(
        "guardSignal" + str(len(session.history)), lambda ok: observed.append(ok)
    )
    target.evaluate(
        """(e,n)=>document.addEventListener('click',ev=>{let ok=ev.isTrusted&&e.contains(ev.target);if(!ok){ev.preventDefault();ev.stopImmediatePropagation()}window[n](ok)}, {capture:true,once:true})""",
        "guardSignal" + str(len(session.history)),
    )
    if session.simple:
        subject = re.sub(
            r" (control|button|link|filter|tab) is visible.*",
            "",
            norm(session.simple).removeprefix("the "),
        )
        required_role = re.search(r" (button|link|tab) is visible", norm(session.simple))
        if required_role and options[0]["role"] != required_role[1]:
            raise ValueError("unrelated prerequisite")
        if subject not in norm(action):
            raise ValueError("unrelated prerequisite")
        if " in the table" in norm(session.simple) and not target.evaluate(
            "e=>!!e.closest('table,[role=table],[role=grid]')"
        ):
            raise ValueError("missing table context")
        if " filter is visible" in norm(session.simple) and not target.evaluate(
            "(e,x)=>[...document.querySelectorAll('summary,legend,h2,h3,label')].some(el=>el.offsetWidth&&el.innerText.toLowerCase().includes(x))",
            subject,
        ):
            raise ValueError("missing filter heading")
    target.click(trial=True, timeout=4000)
    if session.simple:
        session.trace.append(
            dict(
                assertion=session.simple, passed=True, kind="actionability", label=label
            )
        )
    target.click(timeout=5000)
    p.wait_for_timeout(300)
    session.trace.append(dict(action="click", label=label, observed=observed))
    if observed != [True]:
        raise ValueError("unconfirmed event")
    session.capture_state(action)


engine.execute_action = guarded_click


from .observations import observations
from .policy import browser_action, initial_number, field_observation, caption_target, field_label, visible_field, compare_change, grounded_scope, input_checkpoint, change_field, described_control, item_values, reload_page, selection_context


def decide(spec, e, requirement, action):
    scope = spec.get("scope")
    key = norm(spec.get("key") or "").strip(":")
    value = " ".join((spec.get("value") or "").split())
    if scope == "initial_number":
        return initial_number(spec, e)
    if scope == "visible_field" and field_label(requirement) == spec.get("key"):
        return visible_field(spec["key"], e["field"])
    if not grounded_scope(scope, requirement):
        raise ValueError("ungrounded scope")
    if scope == "message":
        if not e["message"]:
            raise ValueError("no observed message")
        ans = ask(
            "judge",
            'Decide semantic entailment. Ignore punctuation, quoting and added words when meaning is preserved. Check entity and outcome including negation. Return {"status":"pass" or "fail" or "unknown","index":zero-based integer of supporting or contradicting message,"reason":string}. Unknown if insufficient.',
            dict(requirement=requirement, messages=e["message"]),
        )
        idx = ans.get("index")
        if type(idx) != int or not 0 <= idx < len(e["message"]):
            raise ValueError("missing evidence reference")
        return dict(ans, quote=e["message"][idx])
    checkpoint = input_checkpoint(action, requirement)
    if checkpoint and checkpoint == spec:
        kind = "select" if scope == "selection" else "fill"
        actual = field_observation(spec["key"], e[scope], kind)["value"]
        return dict(status="pass" if actual == spec["value"] else "fail",
                    scope=scope, quote=actual, reason="exact input value after capture")
    if not value or value not in requirement:
        raise ValueError("ungrounded comparison value")
    if scope in ("field", "selection"):
        if not key or key not in norm(requirement):
            raise ValueError("ungrounded scope")
        values = [
            x["value"]
            for x in e[scope]
            if norm(x["key"]).strip(":").removeprefix("by ") == key
        ]
        if not values and scope == "field":
            values = [field_observation(spec["key"], e["field"])["value"]]
        if len(values) != 1:
            raise ValueError("ambiguous field or selection")
    elif scope == "items":
        values = item_values(e)
    elif scope == "table":
        if len(e["table"]) != 1:
            raise ValueError("ambiguous table")
        values = [x for row in e["table"][0]["rows"] for x in row]
    elif scope in ("heading", "lines", "button", "tab"):
        values = e[scope]
    else:
        raise ValueError("unsupported predicate")
    if not values and scope != "heading":
        raise ValueError("empty evidence")
    found = any(" ".join(x.split()) == value for x in values)
    return dict(
        status="pass" if found else "fail",
        scope=scope,
        quote=value if found else values[:10],
        reason="exact comparison with complete visible scope",
    )


def guarded_run(session, step, reports, spec):
    kind, label, value = browser_action(step.action)
    session.simple = None
    session.trace.append(dict(predicate=spec))
    try:
        if kind in ("observe", "reload") and step.condition == "Page ready":
            session.page.wait_for_load_state("domcontentloaded")
            session.trace.append(dict(assertion=step.condition, passed=True, kind="readiness"))
        elif kind in ("fill", "select", "check", "uncheck") and (
            step.condition == f"The {label} control is visible." or field_label(step.condition) == label
        ):
            # change_field verifies visibility on the same pinned element before acting.
            session.simple = step.condition
        elif kind == "click" and re.fullmatch(
            r"The (?!(?:.*\b(?:and|or|not)\b))[^.!?]+ (control|button|link|filter|tab) is visible(?: in the table)?[.]",
            step.condition,
        ):
            session.simple = step.condition
        else:
            engine.verify_precondition(session, step)
        before = None
        if spec["scope"] == "change":
            if kind == "observe":
                before = getattr(session, "prior_action_snapshot", None)
                if before is None:
                    raise ValueError("missing change action")
            else:
                before = observations(session.page)
        session.prior_action_snapshot = (
            (before or observations(session.page)) if kind not in ("observe", "reload") else None
        )
        if kind == "click":
            guarded_click(session, step.action)
        else:
            if kind == "reload":
                reload_page(session.page)
            elif kind != "observe":
                change_field(session.page, kind, label, value)
                if session.simple:
                    session.trace.append(dict(assertion=step.condition, passed=True, kind="actionability"))
            session.trace.append(dict(action=kind, label=label))
            session.capture_state(step.action)
    except engine.BugReport as exc:
        reports.append(exc)
        return
    e = observations(session.page)
    session.trace.append(dict(evidence=e))
    try:
        with selection_context(
            session.history[-1],
            e["selection"] if spec["scope"] == "selection" else [],
        ):
            check = step
            if field_label(step.expectation):
                check = Step(condition=step.condition, action=step.action,
                             expectation=f"A visible field is labelled {json.dumps(spec['key'], ensure_ascii=False)}. Its value may be empty.")
            elif kind == "fill" and input_checkpoint(step.action, step.expectation):
                check = Step(condition=step.condition, action=step.action,
                             expectation=f"Field {label} contains exactly {json.dumps(value, ensure_ascii=False)}.")
            engine.verify_postcondition(session, check)
    except engine.BugReport as exc:
        reports.append(exc)
    verdict = (compare_change(spec, before, e) if before is not None
               else decide(spec, e, step.expectation, step.action))
    session.trace.append(dict(independent=verdict))
    if verdict["status"] == "fail":
        reports.append("Independent discrepancy: " + str(verdict))
        return
    if verdict["status"] != "pass" or reports:
        raise ValueError("inconclusive or disagreeing checks")


def execute_step(session, data):
    step = Step(
        condition=data["condition"], action=data["action"], expectation=data["expected"]
    )
    session.trace = []
    reports = []
    result = dict(status="held", actual="Incomplete precondition or evidence")
    try:
        guarded_run(session, step, reports, data["predicate"])
        if reports and not any("independent" in x for x in session.trace):
            result["actual"] = "Precondition not confirmed"
        independent = [x["independent"] for x in session.trace if "independent" in x]
        checks = [x["passed"] for x in session.trace if "passed" in x]
        if len(independent) == 1 and len(checks) == 2 and checks[0]:
            verdict = independent[0]
            actual = str(verdict.get("quote", ""))[:400]
            if verdict["status"] == "pass" and checks[1] and not reports:
                result = dict(status="passed", actual=actual)
            elif verdict["status"] == "fail" and not checks[1]:
                result = dict(status="failed", actual=actual)
            else:
                result = dict(status="held", actual="Conflicting observations")
    except Exception as exc:
        reason = type(exc).__name__
        if isinstance(exc, ValueError) and str(exc) in {
            "unconfirmed starting state", "ambiguous numeric evidence", "missing change action",
            "unverified label", "ambiguous or missing control", "unrelated prerequisite",
            "missing table context", "missing filter heading", "unconfirmed event",
            "no observed message", "missing evidence reference", "ungrounded comparison value",
            "ungrounded scope", "ambiguous field or selection", "ambiguous table",
            "unsupported predicate", "empty evidence", "inconclusive or disagreeing checks",
            "ambiguous item collection", "unsupported browser action", "unavailable field",
            "unsupported field or ambiguous option", "unconfirmed input",
            "unexpected reload origin", "unconfirmed reload", "checkbox already in requested state",
        }:
            reason = str(exc)
        result["actual"] = "Insufficient evidence (" + reason + ")"
    page = session.page
    mask = page.locator(
        "input,select,textarea,[contenteditable],[data-sensitive],[autocomplete],iframe"
    )
    result["png"] = base64.b64encode(page.screenshot(mask=[mask])).decode()
    return result


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/usr/bin/chromium")
        page = browser.new_page(
            viewport=dict(width=1440, height=900), service_workers="block"
        )
        page.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith("http://127.0.0.1:8080/")
                else route.abort()
            ),
        )
        page.set_default_timeout(5000)
        page.goto("http://127.0.0.1:8080/")
        session = None
        for line in sys.stdin.buffer:
            # Session captures its first frame via the same request/response pipe.
            # Consume the work item before the first model RPC reads its reply.
            if session is None:
                session = Session(page, cfg)
            emit(execute_step(session, json.loads(line)))
        browser.close()


if __name__ == "__main__":
    main()
