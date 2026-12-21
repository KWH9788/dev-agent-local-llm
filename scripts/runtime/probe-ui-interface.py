"""Read only locator facts from the isolated app, never its source, input values or output text."""
import json
import socket
import time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,Error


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
    for (const el of nodes) {
        if (!shown(el)) continue;
        const {x,y,width,height} = el.getBoundingClientRect();
        if (!width || !height) continue;
        const hit = document.elementFromPoint(x+width/2,y+height/2);
        const active = !el.matches(':disabled') && !el.closest('[inert],[aria-disabled=true]');
        const label = el.getAttribute('aria-label')?.trim();
        if (!label && el.querySelector('input,textarea,select,output,[contenteditable]')) return null;
        const name = label || (el.innerText || '').trim();
        if (name.length > 500) return null;
        result.push({id:result.length,tagName:el.tagName,textContent:name,
            context:caption(el),x,y,width,height,visible:!!(name && active && hit && el.contains(hit))});
    }
    return result;
}"""

deadline=time.monotonic()+20
while time.monotonic()<deadline:
    try:
        with socket.create_connection(('127.0.0.1',8080),timeout=.5):break
    except OSError:time.sleep(.2)
roles=['button','textbox','spinbutton','searchbox','checkbox','radio','switch','combobox','listbox']
region_roles=('list','listbox','table','grid','dialog')
controls=[];regions=[];errors=[];truncated=False
with sync_playwright() as p:
    browser=p.chromium.launch()
    context=browser.new_context(service_workers='block',accept_downloads=False)
    def guard(route):
        url=urlsplit(route.request.url)
        if url.scheme=='http' and url.netloc=='127.0.0.1:8080':route.continue_()
        else:errors.append('Blocked destination: '+route.request.url[:400]);route.abort()
    context.route('**/*',guard)
    page=context.new_page();page.set_default_timeout(2000)
    page.on('pageerror',lambda error:errors.append(str(error)[:500]))
    try:
        try:page.goto('http://127.0.0.1:8080',timeout=20000)
        except Error as error:errors.append(str(error)[:500])
        for role in roles:
            nodes=page.get_by_role(role)
            for index in range(min(nodes.count(),100)):
                if len(controls)>=100:truncated=True;break
                node=nodes.nth(index)
                # Trusted constant DOM accessor. It deliberately does not read .value or output content.
                value=node.evaluate('''element => ({tag:element.tagName.toLowerCase(),
                    input_type:element.getAttribute('type')||'',aria_label:element.getAttribute('aria-label')||'',
                    label:Array.from(element.labels||[]).map(label=>label.textContent.trim()).join(' ')})''')
                value['role']=role
                value['visible_text']=node.inner_text() if role=='button' else ''
                controls.append({key:str(text).replace('\x00','\\0')[:500] for key,text in value.items()})
        nodes=page.locator('[aria-label]')
        truncated=truncated or nodes.count()>100
        for index in range(min(nodes.count(),100)):
            value=nodes.nth(index).evaluate('''element => ({tag:element.tagName.toLowerCase(),
                aria_label:element.getAttribute('aria-label')||'',declared_role:element.getAttribute('role')||''})''')
            regions.append({key:str(text).replace('\x00','\\0')[:500] for key,text in value.items()})
        region_counts={role:min(1001,page.get_by_role(role).count()) for role in region_roles}
        try:
            buttons=page.get_by_role('button').evaluate_all(BUTTONS)
        except Error:
            buttons=None
        print(json.dumps({'schema_version':1,'buttons':buttons,'controls':controls,'named_regions':regions,'region_counts':region_counts,
                          'errors':[e.replace('\x00','\\0')[:500] for e in errors[:30]],'truncated':truncated},ensure_ascii=False))
    finally:context.close();browser.close()
