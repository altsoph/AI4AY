"""Real media + browser/export checks, isolated from the user's library/reviews."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,sys,tempfile,time,urllib.request,zipfile
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from ai4ay.storage import atomic_json
OUT=ROOT/'build';OUT.mkdir(exist_ok=True)
SOURCE=Path(os.environ.get('AI4AY_TEST_SOURCE',str(ROOT)))
data=Path(tempfile.mkdtemp(prefix='qa-library-',dir=OUT));(data/'public').mkdir()
manifest=json.loads((SOURCE/'data/public/manifest.json').read_text(encoding='utf8'))
tracks=[next(t for t in manifest['tracks'] if t.get('round')=='04' and t['source']==source) for source in ['ace-step','skytnt']]
manifest.update(tracks=tracks,batch='qa-'+data.name,defaultSource='round-04');atomic_json(data/'public/manifest.json',manifest)
def copy(source,target):
    target.parent.mkdir(parents=True,exist_ok=True)
    try:os.link(source,target)
    except OSError:shutil.copy2(source,target)
for track in tracks:
    for name in track['files'].values():copy(SOURCE/'data/public'/name,data/'public'/name)
for path in (SOURCE/'data/revision-04').rglob('*'):
    if path.is_file() and path.parent.name not in ['public','before-publish']:copy(path,data/'revision-04'/path.relative_to(SOURCE/'data/revision-04'))
base='http://127.0.0.1:8882'
def start_server():
    log=(data/'server.log').open('a',encoding='utf8')
    process=subprocess.Popen([sys.executable,'-u',str(ROOT/'main.py'),'--port','8882','--data',str(data)],cwd=ROOT,stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    for _ in range(100):
        try:urllib.request.urlopen(base+'/api/health',timeout=.2);return process,log
        except Exception:
            if process.poll() is not None:raise RuntimeError('Test server exited')
            time.sleep(.1)
    raise RuntimeError('Test server failed to start')
process,log=start_server()
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport=dict(width=1450,height=1150),accept_downloads=True);page.add_init_script("localStorage.setItem('ai4ay:language','ru')");errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(base);page.wait_for_selector('#listen:not([hidden])');assert page.locator('[data-track]:visible').count()==2
        for track in tracks:
            page.locator('[data-track="'+track['id']+'"]').click()
            for mode in ['ayumi','lead','audio','original']:
                if mode not in track['files']:continue
                page.locator('#renderer').select_option(mode)
                page.evaluate('document.querySelector("audio").play()')
                page.wait_for_function('document.querySelector("audio").currentTime>.08')
        page.evaluate('document.querySelector("audio").pause()')
        page.locator('#library-model').select_option('ace');assert page.locator('[data-track]:visible').count()==1
        page.locator('#library-search').fill('zzzz-unmatched');assert page.locator('[data-track]:visible').count()==0
        page.locator('#library-search').fill('');page.locator('#library-model').select_option('all')
        ident=tracks[1]['id'];page.locator('[data-track="'+ident+'"]').click();page.locator('[data-rating="5"]').click()
        page.locator('#comment').fill('Проверка сохранения отзыва');page.wait_for_function("document.querySelector('#save-status').textContent.includes('Сохранено')")
        page.locator('#track-export details:first-of-type summary').click()
        page.locator('#description-edit').fill('Музыка для туманной переправы — тест экспорта')
        page.wait_for_function("document.querySelector('#description-status').textContent==='Описание сохранено'")
        page.reload();page.wait_for_selector('#listen:not([hidden])')
        assert page.locator('#comment').input_value()=='Проверка сохранения отзыва'
        page.locator('#track-export details:first-of-type summary').click();page.wait_for_function("document.querySelector('#description-edit').value.includes('туманной')")
        old=page.request.get(base+'/api/feedback').json()['tracks'][ident]
        bad=dict(old,revision=0,batch=manifest['batch'],comment='stale')
        assert page.request.put(base+'/api/feedback/'+ident,data=bad).status==409
        assert page.request.post(base+'/api/exports',data={'ids':[ident]},headers={'Origin':'https://example.com'}).status==403
        name=tracks[0]['files']['original'];response=page.request.get(base+'/media/'+name,headers={'Range':'bytes=20-39'});assert response.status==206 and len(response.body())==20
        page.locator('#select-good').click();assert page.locator('#export-count').inner_text()=='1'
        page.locator('[data-track="'+tracks[0]['id']+'"]').click();page.locator('#include-export').check();assert page.locator('#export-count').inner_text()=='2'
        with page.expect_download(timeout=120000) as event:page.locator('#export-selected').click()
        archive=data/'checked-export.zip';event.value.save_as(archive)
        with zipfile.ZipFile(archive) as z:
            checks=json.loads(z.read('SHA256SUMS.json'));assert set(checks)==set(z.namelist())-{'SHA256SUMS.json'}
            for name,digest in checks.items():assert hashlib.sha256(z.read(name)).hexdigest()==digest,name
            names=z.namelist();assert len(names)==len(set(names))
            assert json.loads(z.read(ident+'/review.json'))['rating']==5
            assert 'туманной' in z.read(ident+'/description.md').decode('utf8')
            assert any(n.endswith('.npz') for n in names)
            assert any('/generation/' in n for n in names)
            assert any('/attempts/' in n for n in names)
            assert any(n.endswith('.ym') for n in names)
            mp3s=[n for n in names if n.endswith('.mp3')]
            for number,name in enumerate(mp3s):
                target=data/f'checked-{number}.mp3';target.write_bytes(z.read(name))
                probe=json.loads(subprocess.check_output([str(ROOT/'.runtime/ffprobe.exe'),'-v','quiet','-show_format','-of','json',str(target)]))
                assert float(probe['format']['duration'])>5
                if name.startswith(ident+'/'):assert 'туманной' in probe['format']['tags']['comment']
        page.locator('#generator-panel summary').click();page.locator('#gen-preset').select_option('custom')
        assert page.locator('#gen-model').input_value()=='both';assert page.locator('#gen-prompt').is_visible()
        page.screenshot(path=str(OUT/'ai4ay-desktop.png'),full_page=False)
        page.set_viewport_size(dict(width=390,height=844));page.screenshot(path=str(OUT/'ai4ay-mobile.png'),full_page=True)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'mobile overflow'
        assert not errors,errors
        browser.close()
    process.terminate();process.wait(timeout=10);log.close();process,log=start_server()
    state=json.load(urllib.request.urlopen(base+'/api/feedback'));assert state['tracks'][ident]['rating']==5
    result=dict(ok=True,tracks=2,mp3s=len(mp3s),archiveMembers=len(names),checksums=True,reviewSurvivedRestart=True,errors=errors,testData=str(data))
    atomic_json(OUT/'smoke-results.json',result);print(json.dumps(result,ensure_ascii=False))
finally:process.terminate();process.wait(timeout=10);log.close()
