import time
from playwright.sync_api import Error

# One synchronous DOM read. Only names, semantic headings and viewport geometry
# leave the page. Keep blocked peers so a duplicate cannot become unique.
BUTTONS = r"""nodes => {
    if (nodes.length > 100) return null;
    const group = 'tr,[role=row],article,section,li,fieldset,dialog,[role=group],[role=dialog],[role=listitem]';
    const title = 'th:not([scope=col]),[role=rowheader],h1,h2,h3,h4,h5,h6,[role=heading],legend';
    const shown = el => el.checkVisibility({opacityProperty:true,visibilityProperty:true})
        && !el.closest('[hidden],[aria-hidden=true]');
    const caption = el => {
        const area = el.closest(group);
        if (!area) return null;
        const headings = Array.from(area.querySelectorAll(title)).filter(h =>
            h.closest(group) === area && shown(h) && !h.closest('button,[role=button]'));
        if (headings.length !== 1) return null;
        const h = headings[0];
        if (h.querySelector('input,textarea,select,button,output,[contenteditable],[role=button]')) return null;
        const name = h.innerText.trim();
        return name.length <= 256 ? name || null : null;
    };
    const result = [];
    for (const [id,el] of nodes.entries()) {
        if (!shown(el)) continue;
        const {x,y,width,height} = el.getBoundingClientRect();
        if (!width || !height) continue;
        const hit = document.elementFromPoint(x+width/2,y+height/2);
        const active = !el.matches(':disabled') && !el.closest('[inert],[aria-disabled=true]');
        const label = el.getAttribute('aria-label')?.trim();
        if (!label && el.querySelector('input,textarea,select,output,[contenteditable]')) return null;
        const name = label || (el.innerText || '').trim();
        if (name.length > 500) return null;
        result.push({id,tagName:el.tagName,textContent:name,
            context:caption(el),x,y,width,height,visible:!!(name && active && hit && el.contains(hit))});
    }
    return result;
}"""


def click_once(page, errors, choose):
    """A single live diagnostic. Never retry a possibly dispatched click."""
    result = {"status": "held", "element_id": None, "before": None, "after": None}
    buttons = page.get_by_role("button")
    try:
        if errors or buttons.count() > 100:
            return result
        handles = buttons.element_handles()
        before = page.evaluate(BUTTONS, handles)
        result["before"] = before
        if not before or errors:
            return result
        selected = choose(before)
        result["element_id"] = selected
        if type(selected) is not int or not any(
                item["id"] == selected and item["visible"] for item in before):
            return result
        handle = handles[selected]
        for trial in (True, False):
            current = buttons.element_handles()
            if (len(current) != len(handles) or page.evaluate(BUTTONS, current) != before
                    or not handle.evaluate("(el, other) => el.isConnected && el === other", current[selected])
                    or errors or len(page.context.pages) != 1):
                return result
            if not trial:
                result["status"] = "dispatch_uncertain"
            handle.click(trial=trial, timeout=1500)

        result["status"] = "clicked_unconfirmed"
        deadline = time.monotonic() + 3
        previous = None
        while time.monotonic() < deadline:
            page.wait_for_timeout(100)
            after = buttons.evaluate_all(BUTTONS)
            result["after"] = after
            if errors or after is None or len(page.context.pages) != 1:
                return result
            if after != before and after == previous:
                result["status"] = "button_state_changed"
                break
            previous = after
        return result
    except Error:
        return result
