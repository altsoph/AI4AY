"""Check real progress snapshots and the polled UI without GPU or user data."""
from pathlib import Path
import contextlib,io,json,os,subprocess,sys,tempfile,threading
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tools/generation'))
from ai4ay.storage import Library,atomic_json,now
from ai4ay.jobs import Jobs
from ai4ay.server import make_server
from ai4ay.exporting import Exporter
from progress import report

with tempfile.TemporaryDirectory() as tmp:
    library=Library(tmp);jobs=Jobs(ROOT,library,start_worker=False)
    job=jobs.submit(dict(model='both',title='Progress test',prompt='A gentle simple tune',count=2))
    ident=job['id'];path=library.data/('revision-'+ident)/'progress.json'
    jobs.update(ident,status='running',message='SkyTNT: генерация и отбор')
    atomic_json(path,dict(key='generate_sky_batch',completed=None,total=None,activity='Загрузка модели',startedAt=now()))
    os.environ['AI4AY_PROGRESS']=str(path)
    server=make_server(ROOT,library,jobs,Exporter(ROOT,library),8885)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page(viewport=dict(width=1280,height=900));errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto('http://127.0.0.1:8885')
            page.wait_for_selector('#active-job-progress:not([hidden]) progress')
            assert page.locator('#active-job-progress progress').get_attribute('value') is None
            assert 'Loading model' in page.locator('#active-job-progress').inner_text()
            # Keep the log expanded while fine-grained progress changes.
            (path.parent/'job.log').write_text('Saved test log',encoding='utf8')
            page.locator('#jobs-panel summary').click();page.locator('[data-job="'+ident+'"] button').filter(has_text='Log').click()
            page.wait_for_selector('.job pre')
            report(1,2,item='Original title',activity='Продолжение MIDI',attempt=2,events=48)
            page.wait_for_function("document.querySelector('#active-job-progress progress').value===1")
            assert page.locator('#active-job-progress progress').get_attribute('max')=='2'
            assert 'Attempt 2' in page.locator('#active-job-progress').inner_text()
            assert 'Events: 48' in page.locator('#active-job-progress').inner_text()
            assert page.locator('.job pre').inner_text()=='Saved test log'
            page.locator('#ui-language').select_option('ru')
            assert 'Попытка 2' in page.locator('#active-job-progress').inner_text()
            assert 'Original title' in page.locator('#active-job-progress').inner_text()
            page.reload();page.wait_for_function("document.querySelector('#active-job-progress progress')?.value===1")
            atomic_json(path,dict(key='render_ayumi',completed=2,total=3))
            jobs.update(ident,message='Рендер AY')
            page.wait_for_function("document.querySelector('#active-job-progress progress').max===3")
            assert jobs.with_progress(jobs.get(ident))['progress']['ready']==2
            jobs.update(ident,status='partial',message='Готово 3 из 4',tracks=['a','b','c'])
            page.wait_for_function("document.querySelector('#active-job-progress progress').max===4")
            assert page.locator('#active-job-progress progress').get_attribute('value')=='3'
            jobs.update(ident,status='done',message='Готово 4 из 4',tracks=['a','b','c','d'])
            page.wait_for_function("document.querySelector('#active-job-progress progress').value===4")
            jobs.update(ident,status='cancelled',message='Остановлено; промежуточные файлы сохранены')
            page.wait_for_function("document.querySelector('#active-job-progress').dataset.status==='cancelled'")
            assert page.locator('#active-job-progress progress').get_attribute('aria-busy')=='false'
            jobs.update(ident,status='running',message='SkyTNT: генерация и отбор',tracks=[])
            atomic_json(path,dict(key='generate_sky_batch',completed=1,total=2,activity='Продолжение MIDI',item='Original title',attempt=2,events=48))
            page.wait_for_function("document.querySelector('#active-job-progress progress').max===2")
            page.locator('#ui-language').select_option('en');page.locator('#generator-panel summary').click()
            page.screenshot(path=str(ROOT/'build/progress-desktop.png'))
            page.set_viewport_size(dict(width=390,height=844));page.screenshot(path=str(ROOT/'build/progress-mobile.png'),full_page=True)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            # A running older server serves new scripts but only exposes job logs.
            jobs.with_progress=lambda state:state
            jobs.update(ident,status='running',message='SkyTNT: генерация и отбор',tracks=[])
            os.environ.pop('AI4AY_PROGRESS',None)
            saved_argv=sys.argv[0];sys.argv[0]='generate_sky_batch.py'
            captured=io.StringIO()
            try:
                with contextlib.redirect_stdout(captured):report(1,3,item='Legacy title',activity='Продолжение MIDI',attempt=3,events=64)
            finally:sys.argv[0]=saved_argv
            marker=captured.getvalue()
            assert json.loads(marker.removeprefix('AI4AY_PROGRESS '))['key']=='generate_sky_batch'
            (path.parent/'job.log').write_text('Older line\n'+marker,encoding='utf8')
            page.wait_for_function("document.querySelector('#active-job-progress progress').max===3")
            assert 'Events: 64' in page.locator('#active-job-progress').inner_text()
            # A preceding stage's progress must not carry into the next stage.
            jobs.update(ident,message='Рендер AY')
            page.wait_for_function("!document.querySelector('#active-job-progress progress').hasAttribute('value')")
            node_marker=subprocess.check_output(['node','--input-type=module','-e',"process.argv[1]='render_ayumi.mjs';const {report}=await import('./tools/generation/progress.mjs');await report(1,2,'Node title');"],cwd=ROOT,text=True,encoding='utf8')
            (path.parent/'job.log').write_text(marker+node_marker,encoding='utf8')
            page.wait_for_function("document.querySelector('#active-job-progress progress').max===2 && document.querySelector('#active-job-progress progress').value===1")
            assert 'Tracks prepared: 1 / 4' in page.locator('#active-job-progress').inner_text()
            assert 'Node title' in page.locator('#active-job-progress').inner_text()
            assert not errors,errors
            browser.close()
    finally:server.shutdown();server.server_close();thread.join();jobs.close();os.environ.pop('AI4AY_PROGRESS',None)
print('PASS: loading, stage counts, attempts/events, prepared counts, terminal states, logs, reload, EN/RU, mobile, and older running server compatibility')
