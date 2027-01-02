def observations(page):
    return page.evaluate(
        """()=> {
 const root=document.querySelector('main')||document.body
 const all=(selector,node=root)=>[...node.querySelectorAll(selector)].filter(e=>e.checkVisibility({visibilityProperty:true,opacityProperty:true}) && e.getClientRects().length)
 const text=e=>e.innerText.trim()
 const fieldName=e=>{
   const label=e.labels?.[0]?.cloneNode(true)
   label?.querySelectorAll('input,select,textarea').forEach(n=>n.remove())
   return e.getAttribute('aria-label')||label?.textContent.trim()||e.getAttribute('placeholder')||e.name
 }
 const outputs=all('output,[role=status],p,span,div,strong').filter(e=>!e.children.length&&!e.closest('button,a,input,select,[role=button],[role=tab],[role=link]')&&/^-?[0-9]{1,18}$/.test(text(e)))
 return {
  center_numbers:outputs.filter(e=>{
    const r=e.getBoundingClientRect()
    return Math.abs(r.x+r.width/2-innerWidth/2)<innerWidth/6 && Math.abs(r.y+r.height/2-innerHeight/2)<innerHeight/6
  }).map(text),
  numeric_outputs:outputs.map(text),
  heading:all('h1,h2,h3,h4,h5,h6,[role=heading]').map(text),
  tab:all('[role=tab]').map(e=>e.getAttribute('aria-label')||text(e)),
  button:all('button:not([role]),[role=button],input[type=button]:not([role]),input[type=submit]:not([role])').map(e=>e.getAttribute('aria-label')||text(e)||e.value),
  field:all('input:not([type=password],[type=hidden],[type=checkbox],[type=radio],[type=submit],[type=button],[type=reset],[type=file]),textarea,select').map(e=>({key:fieldName(e),value:e.value})),
  selection:all('select:not([multiple])').filter(e=>e.selectedIndex>=0).map(e=>({key:fieldName(e),value:e.selectedOptions[0].label})).concat(all('[aria-selected=true],[aria-current=true],.selected,input:checked').map(e=>({key:e.closest('details,fieldset,section')?.querySelector('summary,legend,h2,h3')?.innerText||'',value:e.matches('input:checked')?(fieldName(e)||e.value):text(e)}))),
  lists:all('ul,ol,[role=list]').map(t=>all(':scope > li,:scope > [role=listitem]',t).map(text)),
  table:all('table,[role=table],[role=grid]').map(t=>({headers:all('thead th,[role=columnheader]',t).map(text),rows:all('tbody tr,[role=row]',t).filter(r=>r.closest('table,[role=table],[role=grid]')===t).map(r=>all('th,td,[role=cell],[role=gridcell],[role=rowheader]',r).filter(c=>c.closest('tr,[role=row]')===r).map(text))})),
  message:all('output,[role=log],.error,.success,.message,.notice,[id=message],[id=error],[id=status],[role=alert],[role=status],.messages li,[class*="message" i] > li,[class*="notice" i],[aria-live="polite"],[aria-live="assertive"],.errorlist li,.alert,.notification',document).map(text).filter(Boolean),
  lines:text(root).split(/\\n/).map(x=>x.trim()).filter(Boolean)
 }
}"""
    )
