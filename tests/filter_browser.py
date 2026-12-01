"""Annotation filters/sorting with browser-only fixtures; never write user reviews."""
from pathlib import Path
import os,hashlib,json
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1];BASE=os.environ.get('AI4AY_TEST_URL','http://127.0.0.1:8878')
feedback_path=Path(os.environ.get('AI4AY_TEST_DATA',str(ROOT/'data')))/'feedback.json';before=hashlib.sha256(feedback_path.read_bytes()).hexdigest()
with sync_playwright() as p:
    browser=p.chromium.launch(channel='chrome',headless=True)
    context=browser.new_context(viewport=dict(width=1450,height=1150))
    context.add_init_script("localStorage.setItem('ai4ay:language','ru')")
    manifest=context.request.get(BASE+'/media/manifest.json').json();tracks=manifest['tracks'];ids=[t['id'] for t in tracks]
    assert len(ids)>=10
    reviews={}
    # Whitespace is not an annotation. Comment-only and decision-only are annotations.
    samples=[(5,'keep','Тихий вальс',5),(3,'revise','Слишком резкий бас',2),(1,'reject','',3),(0,'keep','',1),(0,'','Ещё один БАС',4),(0,'','   ',9),(4,'reject','спорно',6)]
    for ident,(rating,decision,comment,day) in zip(ids,samples):reviews[ident]=dict(rating=rating,decision=decision,comment=comment,revision=1,updatedAt=f'2026-11-{day:02d}T12:00:00Z')
    # Put a high rating in a later A/B family to exercise global ordering.
    reviews[ids[-1]]=dict(rating=5,decision='revise',comment='',revision=1,updatedAt='2026-11-07T12:00:00Z')
    def feedback(route):
        request=route.request
        if request.method=='GET':return route.fulfill(json=dict(batch=manifest['batch'],tracks=reviews))
        value=request.post_data_json;ident=request.url.rsplit('/',1)[1]
        saved={k:value[k] for k in ['rating','decision','comment']};saved.update(revision=value['revision']+1,updatedAt='2026-12-01T23:00:00Z');reviews[ident]=saved;route.fulfill(json=saved)
    context.route('**/api/feedback',feedback);context.route('**/api/feedback/*',feedback)
    page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(BASE);page.wait_for_selector('#listen:not([hidden])');page.locator('#library-reset').click()
    def shown():return page.locator('[data-track]:visible').evaluate_all('(nodes)=>nodes.map(n=>n.dataset.track)')
    def choose(key,value):page.locator('#library-'+key).select_option(value)
    def reset():page.locator('#library-reset').click()
    assert shown()==ids
    choose('review','reviewed');assert set(shown())==set(ids[:5]+[ids[6],ids[-1]])
    choose('review','unreviewed');assert len(shown())==len(ids)-7 and ids[5] in shown()
    reset();choose('rating','none');assert ids[3] in shown() and ids[4] in shown() and ids[0] not in shown()
    choose('decision','keep');assert shown()==[ids[3]]
    reset();choose('decision','revise');choose('rating','3');choose('comment','yes');assert shown()==[ids[1]]
    page.locator('#library-comment-text').fill('БАС');assert shown()==[ids[1]]
    choose('rating','4');assert shown()==[];assert page.locator('#filter-empty').is_visible()
    reset();page.locator('#library-comment-text').fill('бас');assert shown()==[ids[1],ids[4]]
    reset();choose('review','good');assert set(shown())=={ids[0],ids[3],ids[-1]}
    reset();choose('comment','yes');assert shown()==[ids[0],ids[1],ids[4],ids[6]]
    choose('comment','no');assert ids[5] in shown() and ids[4] not in shown()
    reset();choose('sort','rating-desc');assert shown()[:5]==[ids[0],ids[-1],ids[6],ids[1],ids[2]]
    choose('sort','rating-asc');assert shown()[:5]==[ids[2],ids[1],ids[6],ids[0],ids[-1]]
    choose('sort','unreviewed-first');assert shown()[-7:]==ids[:5]+[ids[6],ids[-1]]
    choose('sort','reviewed-first');assert shown()[:7]==ids[:5]+[ids[6],ids[-1]]
    choose('sort','decision');assert shown()[:6]==[ids[0],ids[3],ids[1],ids[-1],ids[2],ids[6]]
    choose('sort','comment-first');assert shown()[:4]==[ids[0],ids[1],ids[4],ids[6]]
    choose('sort','updated-desc');assert shown()[:7]==[ids[-1],ids[6],ids[0],ids[4],ids[2],ids[1],ids[3]]
    choose('sort','updated-asc');assert shown()[:7]==[ids[3],ids[1],ids[2],ids[4],ids[0],ids[6],ids[-1]]
    # Playback navigation follows displayed order, including an out-of-filter selection.
    choose('sort','rating-desc');page.locator('[data-track="'+ids[0]+'"]').click();page.locator('#next').click()
    assert page.evaluate('window.ai4ay.current.id')==ids[-1]
    choose('decision','reject');assert page.locator('#selection-filter-note').is_visible()
    page.locator('#next').click();assert page.evaluate('window.ai4ay.current.id')==ids[6]
    page.evaluate('document.querySelector("audio").pause()')
    # A pending edit stays attached to its track while filtering it out of the list.
    page.locator('#comment').fill('Новый комментарий без потерь')
    source=page.evaluate('document.querySelector("audio").src')
    choose('decision','keep');choose('sort','updated-desc')
    assert page.evaluate('document.querySelector("audio").src')==source
    assert page.locator('#comment').input_value()=='Новый комментарий без потерь'
    page.wait_for_function("document.querySelector('#save-status').textContent.includes('Сохранено')")
    assert reviews[ids[6]]['comment']=='Новый комментарий без потерь'
    # Persistence is scoped to the library; selected track remains accessible by hash.
    page.reload();page.wait_for_selector('#listen:not([hidden])')
    assert page.locator('#library-decision').input_value()=='keep'
    assert page.locator('#library-sort').input_value()=='updated-desc'
    assert page.locator('#comment').input_value()=='Новый комментарий без потерь'
    assert page.locator('#selection-filter-note').is_visible()
    reset();assert shown()==ids
    # Selecting a low card must not jump the catalogue to its start.
    card=page.locator('[data-track="'+ids[-2]+'"]');card.scroll_into_view_if_needed();scroll=page.evaluate('scrollY');card.click()
    assert abs(page.evaluate('scrollY')-scroll)<5
    page.locator('.annotation-filters').scroll_into_view_if_needed();page.screenshot(path=str(ROOT/'build/filters-desktop.png'))
    page.set_viewport_size(dict(width=390,height=844));page.locator('.annotation-filters').scroll_into_view_if_needed()
    page.screenshot(path=str(ROOT/'build/filters-mobile.png'))
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    browser.close()
assert hashlib.sha256(feedback_path.read_bytes()).hexdigest()==before
print('PASS: presence, decisions, ratings, comments, combined filters, global ordering, navigation, persistence, pending edits, scroll, mobile; user feedback untouched')
