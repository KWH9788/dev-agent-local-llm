"""Developer observation of the frozen brief; never input to code/check generation or repair."""
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

names=['initial','empty selection','wrong answer','first correct','next question','finished','reset']
checks=[];errors=[];out=Path('/evidence')
with sync_playwright() as p:
    browser=p.chromium.launch();page=browser.new_page();page.set_default_timeout(5000)
    page.on('pageerror',lambda error:errors.append(str(error)))
    try:
        response=page.goto(os.environ['PREVIEW_URL']);assert response.status==200
        score=page.get_by_label('Score',exact=True);message=page.get_by_label('Message',exact=True)
        submit=page.get_by_role('button',name='Submit',exact=True);next_button=page.get_by_role('button',name='Next',exact=True)
        def question(text,choices):
            expect(page.get_by_role('heading',name=text,exact=True)).to_be_visible()
            for choice in choices:expect(page.get_by_role('radio',name=choice,exact=True)).not_to_be_checked()
        expect(page.get_by_role('heading',name='Mini Quiz',exact=True)).to_be_visible()
        question('2 + 3?',['4','5','6']);expect(score).to_have_text('0');expect(message).to_be_empty()
        expect(submit).to_be_enabled();expect(next_button).to_be_disabled();checks.append('initial')
        submit.click();expect(message).to_have_text('Choose an answer');expect(score).to_have_text('0')
        expect(page.get_by_role('heading',name='2 + 3?',exact=True)).to_be_visible()
        expect(submit).to_be_enabled();expect(next_button).to_be_disabled();checks.append('empty selection')
        page.get_by_role('radio',name='4',exact=True).check();submit.click()
        expect(message).to_have_text('Try again');expect(score).to_have_text('0')
        expect(page.get_by_role('heading',name='2 + 3?',exact=True)).to_be_visible()
        expect(submit).to_be_enabled();expect(next_button).to_be_disabled();checks.append('wrong answer')
        page.get_by_role('radio',name='5',exact=True).check();submit.click()
        expect(score).to_have_text('1');expect(message).to_have_text('Correct')
        expect(submit).to_be_disabled();expect(next_button).to_be_enabled();checks.append('first correct')
        next_button.click();question('3 + 4?',['6','7','8']);expect(score).to_have_text('1');expect(message).to_be_empty()
        expect(submit).to_be_enabled();expect(next_button).to_be_disabled();checks.append('next question')
        page.get_by_role('radio',name='7',exact=True).check();submit.click()
        expect(score).to_have_text('2');expect(message).to_have_text('Finished')
        expect(submit).to_be_disabled();expect(next_button).to_be_disabled();checks.append('finished')
        page.get_by_role('button',name='Reset',exact=True).click();question('2 + 3?',['4','5','6'])
        expect(score).to_have_text('0');expect(message).to_be_empty()
        expect(submit).to_be_enabled();expect(next_button).to_be_disabled();checks.append('reset')
    except Exception as error:errors.append(str(error))
    finally:
        page.screenshot(path=str(out/'quiz-oracle.png'),full_page=True);browser.close()
result={'passed':checks==names and not errors,'checks':checks,'unexecuted':names[len(checks):],'errors':errors}
(out/'quiz-oracle.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False))
raise SystemExit(0 if result['passed'] else 1)
