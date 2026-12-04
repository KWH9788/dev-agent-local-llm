"""Trusted bounded browser interpreter. The application cannot read this process or input."""
import base64
import hashlib
import json
import re
import sys
import time
from urllib.parse import parse_qsl, urlsplit

from playwright.sync_api import sync_playwright, Error
from http_probe import observe


BLOCK_STORAGE_WRITES="""(() => {
    const original = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
        if (this === window.localStorage) throw new DOMException('Storage write blocked by test', 'QuotaExceededError');
        return Reflect.apply(original, this, [key, value]);
    };
})()"""

EDITABLE_ROLES = ('textbox', 'spinbutton', 'searchbox')


def target(page,spec):
    if spec['by']=='input':
        textbox, spinbutton, searchbox=(page.get_by_role(role) for role in EDITABLE_ROLES)
        return textbox.or_(spinbutton).or_(searchbox)
    if spec['by']=='role':
        args={'exact':True}
        if 'name' in spec:args['name']=spec['name']
        if 'checked' in spec:args['checked']=spec['checked']
        return page.get_by_role(spec['value'],**args)
    if spec['by']=='label':return page.get_by_label(spec['value'],exact=True)
    if spec['by']=='text_fragment':
        value=' '.join(spec['value'].split())
        pattern=r'\s+'.join(re.escape(word) for word in value.split())
        # A displayed number must match as a whole, including grouped digits and decimals.
        if re.fullmatch(r'[+-]?\d+(?:[.,]\d+)*',value):
            if re.fullmatch(r'[+-]?\d{4,}(?:\.\d+)?',value):
                integer, dot, fraction=value.partition('.')
                grouped=format(int(integer),',')
                if value.startswith('+'):grouped='+'+grouped
                pattern=f'(?:{pattern}|{re.escape(grouped+dot+fraction)})'
            pattern=r'(?<!\d)(?<!\d[.,])'+pattern+r'(?!\d|[.,]\d)'
            if value[0].isdigit():
                pattern=r'(?<![+\-−])'+pattern
        return page.get_by_text(re.compile(pattern)).filter(visible=True)
    return page.get_by_text(spec['value'],exact=True)


class InitialButton:
    """Pin one initial DOM node; a rename is allowed, replacement is not silently rebound."""
    def __init__(self,page,spec):
        locator=target(page,spec)
        self.initial_count=locator.count()
        self.node=locator.element_handle() if self.initial_count==1 else None

    def count(self):
        if self.node is None:raise ValueError('Initial button must resolve to exactly one DOM element')
        return 1 if self.node.evaluate('element => element.isConnected') else 0

    def wait_for(self,state):
        if self.count()!=1:raise ValueError('Initial button is missing, ambiguous or detached')
        self.node.wait_for_element_state(state)

    def bounding_box(self,timeout=None):return self.node.bounding_box()
    def inner_text(self,timeout=None):return self.node.inner_text()
    def is_enabled(self,timeout=None):return self.node.is_enabled()

    def __getattr__(self,name):
        if self.count()!=1:raise ValueError('Initial button is missing, ambiguous or detached')
        return getattr(self.node,name)


def read(page,locator,spec,prop):
    count=locator.count()
    if prop=='count':return count
    if prop=='present':return count>0
    if prop=='visible' and count==0:return False
    if count!=1:return None
    if prop!='visible' and not locator.is_visible():return '' if prop=='text' else None
    if prop=='accessible_name':
        role = spec['value']
        if spec['by']=='input':
            roles = [role for role in EDITABLE_ROLES if locator.and_(page.get_by_role(role)).count()==1]
            if len(roles)!=1:return None
            role = roles[0]
        return accessible_name(page, locator, role)
    if prop=='text':return locator.inner_text(timeout=500)[:8192]
    if prop=='value':return locator.input_value(timeout=500)[:8192]
    if prop=='visible':return locator.is_visible()
    if prop=='enabled':return locator.is_enabled(timeout=500)
    selected=locator.and_(target(page,{**spec,'checked':True})).count()
    unselected=locator.and_(target(page,{**spec,'checked':False})).count()
    return True if selected==1 else False if unselected==1 else None


def accessible_name(page, locator, role):
    """Read only the root name from the pinned Playwright snapshot, never the field value."""
    root = locator.aria_snapshot(timeout=500).partition('\n')[0]
    if not root.startswith('- '):
        return None
    key = root[2:]
    if key.startswith("'"):
        quoted = re.match(r"'(?:[^']|'')*'", key)
        if quoted is None:
            return None
        key = quoted.group()[1:-1].replace("''", "'")
    match = re.match(rf'{re.escape(role)}(?: ("(?:[^"\\]|\\.)*"|/.*?/))?(?= \[|:|$)', key)
    if match is None:
        return None
    encoded = match.group(1)
    name = json.loads(encoded) if encoded and encoded.startswith('"') else encoded or ''
    # Snapshots can omit names. Recheck the observed name on the uniquely resolved control.
    exact = page.get_by_role(role, name=name, exact=True)
    if len(name) <= 8192 and locator.count() == 1 and locator.and_(exact).count() == 1:
        return name
    return None


def main():
    case=json.load(sys.stdin)
    errors=[];responses=[]
    public_path=case.get('public_data_path')
    fixtures={}
    seen=set()
    held={}
    local_requests=[]
    expected_http_errors=set()
    with sync_playwright() as p:
        browser=p.chromium.launch()
        context=browser.new_context(viewport={'width':960,'height':640},service_workers='block',accept_downloads=False)
        def guard(route):
            url=urlsplit(route.request.url)
            if url.scheme!='http' or url.netloc!='127.0.0.1:8080':
                errors.append('Blocked destination: '+route.request.url[:500]);route.abort()
                return
            if public_path and len(local_requests)<30 and route.request.resource_type in ('xhr','fetch'):
                local_requests.append(route.request.url[:300])
            if url.path!=public_path:
                route.continue_()
                return
            try:
                query=sorted(parse_qsl(url.query,keep_blank_values=True,strict_parsing=True,max_num_fields=12))
            except ValueError:
                query=[]
            for identifier,fixture in fixtures.items():
                if (identifier not in seen and route.request.method=='GET'
                        and query==sorted(fixture['query'].items())):
                    seen.add(identifier)
                    if fixture['hold']:
                        held[identifier]=route
                    else:
                        fulfill(route,fixture)
                    return
            errors.append('Unexpected public data request: '+route.request.url[:500])
            route.abort()

        def fulfill(route,fixture):
            if fixture['status']>=400:
                expected_http_errors.add(route.request.url)
            route.fulfill(status=fixture['status'],content_type='application/json',body=fixture['body'])

        def console(message):
            if message.type!='error':
                return
            if (message.location.get('url') in expected_http_errors
                    and message.text.startswith('Failed to load resource: the server responded with a status of ')):
                return
            errors.append(message.text[:1000])

        context.route('**/*',guard)
        page=context.new_page();page.set_default_timeout(3000)
        page.on('pageerror',lambda error:errors.append(str(error)[:1000]))
        page.on('console',console)
        try:
            try:
                response=page.goto('http://127.0.0.1:8080',timeout=20000)
                if response is None or not response.ok or urlsplit(response.url).netloc!='127.0.0.1:8080':
                    errors.append('Initial navigation did not reach a successful isolated app response')
            except Error as error:errors.append(str(error)[:1000])
            initial_specs={}
            for step in case['steps']:
                spec=step.get('target',{})
                if spec.get('bind')=='initial':
                    key=json.dumps(spec,sort_keys=True)
                    initial_specs[key]=spec
            bound={key:InitialButton(page,spec) for key,spec in initial_specs.items()}
            for step in case['steps']:
                row={'op':step['op'],'actual':None,'error':'','count':None,'box':None}
                locator=None
                try:
                    op=step['op']
                    if op=='http':row['actual']=observe(step['request'])
                    elif op=='reload':
                        response=page.reload(timeout=20000)
                        if response is None or urlsplit(response.url).netloc!='127.0.0.1:8080':
                            raise ValueError('Reload did not reach the isolated app')
                        row['actual']=response.status
                        bound={key:InitialButton(page,spec) for key,spec in initial_specs.items()}
                    elif op=='corrupt_storage':
                        row['actual']=page.evaluate("""() => {
                            const store = window.localStorage;
                            const count = store.length;
                            if (count < 1 || count > 1000) throw new Error('Expected bounded stored data before corruption');
                            const keys = Array.from({length: count}, (_, i) => store.key(i));
                            for (const key of keys) store.setItem(key, '{');
                            return count;
                        }""")
                    elif op=='block_storage_writes':
                        page.add_init_script(BLOCK_STORAGE_WRITES)
                        page.evaluate(BLOCK_STORAGE_WRITES)
                    elif op=='public_data_fixture':
                        fixtures[step['fixture']]=step
                    elif op=='public_data_observe':
                        deadline=time.monotonic()+3
                        while step['fixture'] not in seen and time.monotonic()<deadline:
                            page.wait_for_timeout(50)
                        row['actual']={'matched':step['fixture'] in seen,'requests':list(local_requests)}
                    elif op=='public_data_release':
                        route=held.pop(step['fixture'],None)
                        if route is None:
                            raise ValueError('Held public data request was not observed')
                        fulfill(route,fixtures[step['fixture']])
                        page.wait_for_load_state('networkidle',timeout=3000)
                    else:
                        spec=step['target']
                        within=step.get('within')
                        scope=target(page,within) if within is not None else page
                        if within is not None and scope.count()!=1:
                            raise ValueError('Step scope must resolve to exactly one region')
                        locator=bound[json.dumps(spec,sort_keys=True)] if spec.get('bind')=='initial' else target(scope,spec)
                        if op=='expect' and spec['by']=='text' and step['property'] in ('visible','count'):
                            # Match exact text nodes as well as exact whole-element text.
                            literal=json.dumps(spec['value'],ensure_ascii=False)
                            locator=locator.or_(scope.locator(f':text-is({literal})'))
                        if step.get('has') is not None:
                            child = step['has']
                            descendant = target(page,child)
                            if spec.get('value') == 'row' and child.get('value') in ('cell','gridcell'):
                                # Playwright can classify an implicit <th> as a cell when scope is missing.
                                descendant = descendant.and_(page.locator('td, [role="cell"], [role="gridcell"]'))
                            locator = locator.filter(has=descendant)
                        if op=='expect':
                            deadline=time.monotonic()+3
                            while True:
                                row['actual']=read(page,locator,step['target'],step['property'])
                                if within is not None and scope.count()!=1:
                                    raise ValueError('Step scope must resolve to exactly one region')
                                value=step['value'];actual=row['actual']
                                if step['property']=='text' and isinstance(actual,str):
                                    value=' '.join(value.split());actual=' '.join(actual.split())
                                if type(actual) is type(value) and actual==value:break
                                if time.monotonic()>=deadline:
                                    row['error']='Observation timeout: '+step['property'];break
                                time.sleep(.1)
                        else:
                            locator.wait_for(state='visible')
                            if within is not None and scope.count()!=1:
                                raise ValueError('Step scope must resolve to exactly one region')
                            row['count']=locator.count();row['box']=locator.bounding_box(timeout=500)
                            if op=='fill':locator.fill(step['value'])
                            elif op=='select':locator.select_option(step['value'])
                            elif op=='press':locator.press(' ' if step['value']=='Space' else step['value'])
                            else:getattr(locator,op)()
                except (Error,ValueError) as error:row['error']=str(error)[:1000]
                finally:
                    if locator is not None and (step['op']=='expect' or row['count'] is None):
                        try:
                            row['count']=locator.count()
                            if row['count']==1 and locator.is_visible():row['box']=locator.bounding_box(timeout=500)
                        except (Error,ValueError) as error:
                            row['error']=(row['error'] or str(error))[:1000]
                    responses.append(row)
            png=page.screenshot(timeout=10000)
            if len(png)>200000:raise ValueError('Screenshot exceeds the evidence size limit')
            value={'id':case['id'],'responses':responses,'console_errors':[e.replace('\x00','\\0')[:1000] for e in errors[:30]],
                   'screenshot':{'sha256':hashlib.sha256(png).hexdigest(),'png_base64':base64.b64encode(png).decode()}}
            print(json.dumps(value,ensure_ascii=False))
        finally:context.close();browser.close()


if __name__=='__main__':main()
