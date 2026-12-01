"""Real template API and saved job snapshots; no model workers or user data."""
from pathlib import Path
import base64,json,sys,tempfile,threading
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from ai4ay.storage import Library
from ai4ay.jobs import Jobs
from ai4ay.exporting import Exporter
from ai4ay.server import make_server

with tempfile.TemporaryDirectory() as tmp:
    library=Library(tmp);jobs=Jobs(ROOT,library,start_worker=False)
    server=make_server(ROOT,library,jobs,Exporter(ROOT,library),8883)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page(viewport=dict(width=1440,height=1000));errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            # A legacy pending form, language and filter survive the rename.
            page.add_init_script("""if(!localStorage.getItem('test-seeded')){localStorage.setItem('test-seeded','1');localStorage.setItem('musiclab:language','ru');localStorage.setItem('musiclab:last-generation',JSON.stringify({model:'both',preset:'custom',title:'Unfinished theme',prompt:'A quiet melody for piano',description:'Original note'}));}""")
            page.goto('http://127.0.0.1:8883');page.wait_for_function("document.querySelector('#gen-title').value==='Unfinished theme'")
            assert page.title()=='AI4AY'
            assert page.locator('html').get_attribute('lang')=='ru'
            assert page.locator('#gen-description').input_value()=='Original note'
            page.locator('#ui-language').select_option('en')
            assert page.locator('#gen-preset option').count()==1
            page.locator('#gen-title').fill('Station after rain')
            page.locator('#gen-prompt').fill('Slow solo piano, spaced phrases and a gentle answering line.')
            page.locator('#gen-description').fill('A new theme, unrelated to the examples')
            page.locator('#gen-bpm').fill('89');page.locator('#gen-key').select_option('3:minor');page.locator('#gen-meter').select_option('3/4')
            page.locator('#template-new').click()
            page.wait_for_function("document.querySelector('#gen-preset').value.startsWith('user-')")
            ident=page.locator('#gen-preset').input_value()
            page.reload();page.wait_for_function("document.querySelector('#template-update').disabled===false")
            assert page.locator('#gen-title').input_value()=='Station after rain'
            page.locator('#gen-prompt').fill('A revised melody for guitar, calm and lyrical.')
            page.locator('#template-update').click()
            page.wait_for_function("document.querySelector('#template-status').textContent==='Templates saved'")
            assert jobs.presets[0]['captions'][0]=='A revised melody for guitar, calm and lyrical.'
            midi=b'MThd\x00\x00\x00\x06\x00\x00\x00\x01\x01\xe0MTrk\x00\x00\x00\x0d\x00\x90\x3c\x50\x83\x60\x80\x3c\x00\x00\xff\x2f\x00'
            page.locator('#gen-midi').set_input_files(dict(name='my-primer.mid',mimeType='audio/midi',buffer=midi))
            page.locator('#template-update').click()
            page.wait_for_function("document.querySelector('#gen-primer-status').textContent.includes('my-primer.mid')")
            assert base64.b64decode(jobs.presets[0]['primerBase64'])==midi
            page.reload();page.wait_for_function("document.querySelector('#gen-primer-status').textContent.includes('my-primer.mid')")
            assert page.locator('#gen-midi').evaluate('(input)=>input.files.length')==0
            page.locator('#generate').click();page.wait_for_function("document.querySelector('#generation-status').textContent.includes('100')")
            job=jobs.get('100');cfg=json.loads((library.data/job['config']).read_text(encoding='utf8'))
            assert job['requested']==2 and cfg['prompts'][0]['title']=='Station after rain'
            assert (library.data/'revision-100/primer-input.mid').read_bytes()==midi
            frozen=(library.data/job['config']).read_bytes()
            page.on('dialog',lambda dialog:dialog.accept())
            page.locator('#template-delete').click();page.wait_for_function("document.querySelector('#gen-preset').value==='custom'")
            assert jobs.presets==[] and (library.data/job['config']).read_bytes()==frozen
            page.locator('#template-examples').click();page.wait_for_function("document.querySelectorAll('#gen-preset option').length>2")
            assert len(jobs.presets)==10
            # User can choose any model; custom selection never forces ACE.
            page.locator('#gen-model').select_option('sky');page.locator('#gen-preset').select_option('custom')
            assert page.locator('#gen-model').input_value()=='sky'
            page.locator('#gen-model').select_option('both')
            page.screenshot(path=str(ROOT/'build/templates-desktop.png'))
            page.set_viewport_size(dict(width=390,height=844));page.screenshot(path=str(ROOT/'build/templates-mobile.png'),full_page=True)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            assert not errors,errors
            browser.close()
    finally:server.shutdown();server.server_close();thread.join();jobs.close()
print('PASS: custom theme, editable templates, optional examples, MIDI persistence, immutable queued jobs, legacy form migration, EN/RU and mobile')
