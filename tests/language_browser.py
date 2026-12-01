"""Both UI languages, live switching, and untouched user content/state."""
from pathlib import Path
import os,hashlib,json
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1];BASE=os.environ.get('AI4AY_TEST_URL','http://127.0.0.1:8878')
feedback_path=Path(os.environ.get('AI4AY_TEST_DATA',str(ROOT/'data')))/'feedback.json';before=hashlib.sha256(feedback_path.read_bytes()).hexdigest()
with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome',headless=True)
    # Browser language must not override the requested English default.
    context=browser.new_context(viewport=dict(width=1450,height=1150),locale='ru-RU')
    feedback=context.request.get(BASE+'/api/feedback').json();descriptions={};job_requests=[]
    jobs=[dict(id='999',model='ace',status='running',message='ACE: генерация, попытка 2',tracks=[])]
    def reviews(route):
        if route.request.method=='GET':return route.fulfill(json=feedback)
        data=route.request.post_data_json;ident=route.request.url.rsplit('/',1)[1]
        result={k:data[k] for k in ['decision','rating','comment']};result.update(revision=data['revision']+1,updatedAt='2026-12-01T23:30:00Z');feedback['tracks'][ident]=result;route.fulfill(json=result)
    def description(route):
        ident=route.request.url.rsplit('/',1)[1]
        if route.request.method=='GET':return route.fulfill(json=descriptions.get(ident,dict(description='',revision=0)))
        value=route.request.post_data_json;value.update(revision=value['revision']+1);descriptions[ident]=value;route.fulfill(json=value)
    def queue(route):
        if route.request.method=='GET':return route.fulfill(json=jobs)
        job_requests.append(route.request.post_data_json);route.fulfill(status=400,json=dict(error='Нужны название и музыкальное описание'))
    context.route('**/api/feedback',reviews);context.route('**/api/feedback/*',reviews)
    context.route('**/api/descriptions/*',description);context.route('**/api/jobs',queue)
    context.route('**/api/mp3',lambda route:route.fulfill(status=400,json=dict(error='Этот режим недоступен')))
    page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(BASE);page.wait_for_selector('#listen:not([hidden])')
    assert page.locator('html').get_attribute('lang')=='en'
    assert page.locator('#ui-language').input_value()=='en'
    assert page.locator('#library-reset').inner_text()=='Reset filters'
    page.wait_for_function("document.querySelector('#description-status').textContent==='Description saved'")
    assert page.locator('#gen-title').input_value()=='New melody'
    page.locator('#jobs-panel summary').click();page.wait_for_selector('[data-job="999"]')
    assert 'generating, attempt 2' in page.locator('[data-job="999"]').inner_text()
    # All generated UI labels are translated; music metadata is deliberately untouched.
    remaining=page.evaluate("""() => [...document.querySelectorAll('[data-i18n-live], [data-i18n]')].filter(e=>/[\u0400-\u04ff]/.test(e.textContent)&&!['track-title','track-meta'].includes(e.id)).map(e=>[e.id,e.tagName,e.textContent])""")
    assert not remaining,remaining
    title=page.evaluate('window.ai4ay.current.title');track_id=page.evaluate('window.ai4ay.current.id')
    page.locator('#play').click();page.wait_for_function('document.querySelector("audio").currentTime>.08')
    source=page.evaluate('document.querySelector("audio").src')
    page.evaluate('document.querySelector("audio").currentTime=5;window.mediaReloads=0;document.querySelector("audio").addEventListener("loadedmetadata",()=>window.mediaReloads++)')
    comment='Мой комментарий — do not translate';page.locator('#comment').fill(comment)
    page.locator('#ui-language').select_option('ru')
    assert page.locator('html').get_attribute('lang')=='ru'
    assert page.locator('#library-reset').inner_text()=='Сбросить фильтры'
    assert page.locator('#gen-title').input_value()=='Новая мелодия'
    assert 'генерация, попытка 2' in page.locator('[data-job="999"]').inner_text()
    assert page.locator('#comment').input_value()==comment
    assert page.evaluate('document.querySelector("audio").currentTime')>=5
    assert page.evaluate('document.querySelector("audio").src')==source
    assert not page.evaluate('document.querySelector("audio").paused')
    assert page.evaluate('window.mediaReloads')==0
    assert title in page.locator('#track-title').inner_text()
    page.wait_for_function("document.querySelector('#save-status').textContent==='Сохранено на этом компьютере'")
    assert feedback['tracks'][track_id]['comment']==comment
    page.evaluate('document.querySelector("audio").pause()')
    page.locator('#track-export details:first-of-type summary').click()
    description_text='Описание для экспорта / keep verbatim';page.locator('#description-edit').fill(description_text)
    page.locator('#generator-panel summary').click();page.locator('#gen-preset').select_option('custom')
    custom_title='Моя мелодия';prompt='A gentle English waltz for recorder and quiet strings.'
    page.locator('#gen-title').fill(custom_title);page.locator('#gen-prompt').fill(prompt)
    page.locator('#include-export').check();page.locator('#library-rating').select_option('ge4');page.locator('#library-sort').select_option('rating-desc')
    page.locator('#ui-language').select_option('en')
    assert page.locator('#comment').input_value()==comment
    assert page.locator('#description-edit').input_value()==description_text
    assert page.locator('#gen-title').input_value()==custom_title
    assert page.locator('#gen-prompt').input_value()==prompt
    assert page.locator('#include-export').is_checked()
    assert page.locator('#library-rating').input_value()=='ge4'
    assert page.locator('#library-sort').input_value()=='rating-desc'
    page.wait_for_function("document.querySelector('#description-status').textContent==='Description saved'")
    page.locator('#generate').click();page.wait_for_function("document.querySelector('#generation-status').textContent==='A title and musical description are required'")
    assert job_requests[-1]['title']==custom_title and job_requests[-1]['prompt']==prompt
    page.locator('#export-mp3').click();page.wait_for_function("document.querySelector('#export-status').textContent==='This audio version is unavailable'")
    page.screenshot(path=str(ROOT/'build/language-en.png'))
    page.locator('#ui-language').select_option('ru')
    assert page.locator('#generation-status').inner_text()=='Нужны название и музыкальное описание'
    assert page.locator('#export-status').inner_text()=='Этот режим недоступен'
    page.reload();page.wait_for_selector('#listen:not([hidden])')
    assert page.locator('html').get_attribute('lang')=='ru'
    assert page.locator('#gen-title').input_value()==custom_title
    assert page.locator('#gen-prompt').input_value()==prompt
    page.locator('#ui-language').select_option('en');page.reload();page.wait_for_selector('#listen:not([hidden])')
    assert page.locator('html').get_attribute('lang')=='en'
    assert page.locator('#comment').input_value()==comment
    assert page.locator('#library-sort').input_value()=='rating-desc'
    page.set_viewport_size(dict(width=390,height=844));page.evaluate('scrollTo(0,0)');page.screenshot(path=str(ROOT/'build/language-mobile.png'))
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    browser.close()
assert hashlib.sha256(feedback_path.read_bytes()).hexdigest()==before
print('PASS: English default, both languages, live statuses/errors, persisted preference, audio continuity, forms/reviews/descriptions/filter values unchanged, mobile width')
