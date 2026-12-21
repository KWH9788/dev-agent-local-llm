"""Chromium regression for dispatch identity and independent event counts."""
from playwright.sync_api import sync_playwright

from button_action import click_once


def exercise(page, mutation, selection, status, events):
    page.set_content("""<section><h2>North</h2><button>Book</button></section>
        <section><h2>South</h2><button>Book</button></section>
        <button>Help</button>
        <script>
        window.events = [];
        window.onclick = e => {
            const group = e.target.closest('section');
            events.push(group ? group.querySelector('h2').innerText : 'Help');
            if (group) setTimeout(() => e.target.innerText = 'Booked', 300);
        };
        </script>""")

    def choose(before):
        assert [x['context'] for x in before] == ['North', 'South', None]
        page.evaluate(mutation)
        return selection

    result = click_once(page, [], choose)
    assert result['status'] == status, result
    assert page.evaluate('window.events') == events
    if status == 'button_state_changed':
        assert [b['textContent'] for b in result['after']] == ['Book', 'Booked', 'Help']
    if status == 'clicked_unconfirmed':
        assert result['before'] == result['after']


with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    page = browser.new_page()
    exercise(page, 'null', 1, 'button_state_changed', ['South'])
    exercise(page, 'null', 2, 'clicked_unconfirmed', ['Help'])
    for selection in (None, True, 99):
        exercise(page, 'null', selection, 'held', [])
    for change in ('b.replaceWith(b.cloneNode(true))', 'b.disabled=true',
                   'b.style.pointerEvents="none"', 'b.previousSibling.innerText="Other"'):
        exercise(page, '() => {const b=document.querySelectorAll("button")[1];' + change + '}', 1, 'held', [])
    browser.close()
