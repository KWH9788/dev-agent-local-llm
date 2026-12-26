"""Collect model input at capture time, including historical page states."""

import json


def observe(page):
    # Avoid form values and editable text in the accessibility snapshot.
    tree = page.locator("body").aria_snapshot()
    tree = "\n".join(line for line in tree.splitlines()
                     if not any(role in line for role in ("textbox", "searchbox", "/url:")))
    elements = page.evaluate("""() => {
        const rows = [];
        for (const node of document.querySelectorAll('body *')) {
            const r = node.getBoundingClientRect();
            if (!r.width || !r.height || !node.checkVisibility({visibilityProperty:true})) continue;
            const box = [r.left, r.top, r.right, r.bottom].map(Math.round);
            const label = node.getAttribute('aria-label') || node.getAttribute('alt') ||
                (node.childElementCount || node.isContentEditable ||
                 node.matches('textarea, input, select, option') ? '' : node.textContent);
            rows.push([node.localName, node.getAttribute('role'), label.trim().slice(0,120), box]);
            if (rows.length > 500) throw Error('DOM input too large');
        }
        return rows;
    }""")
    if not tree.strip() and not elements:
        raise ValueError("No observable page content")
    text = json.dumps({"accessibility": tree, "dom": elements}, ensure_ascii=False)
    if len(text) > 48000:
        raise ValueError("Snapshot exceeds input budget")
    return text
