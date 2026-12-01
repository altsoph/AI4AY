"""Run library UI regressions against an isolated, worker-free server."""
from pathlib import Path
import json,os,runpy,shutil,sys,tempfile,threading
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from ai4ay.storage import Library
from ai4ay.jobs import Jobs
from ai4ay.exporting import Exporter
from ai4ay.server import make_server
source=Path(os.environ.get('AI4AY_TEST_SOURCE',str(ROOT)))/'data'
with tempfile.TemporaryDirectory(prefix='ai4ay-ui-') as tmp:
    data=Path(tmp);(data/'public').mkdir()
    manifest=json.loads((source/'public/manifest.json').read_text(encoding='utf8'))
    shutil.copy2(source/'public/manifest.json',data/'public/manifest.json')
    shutil.copy2(source/'feedback.json',data/'feedback.json')
    for track in manifest['tracks']:
        for name in track['files'].values():
            if not (data/'public'/name).exists():shutil.copy2(source/'public'/name,data/'public'/name)
    library=Library(data);jobs=Jobs(ROOT,library,start_worker=False)
    server=make_server(ROOT,library,jobs,Exporter(ROOT,library),8884)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        os.environ['AI4AY_TEST_URL']='http://127.0.0.1:8884';os.environ['AI4AY_TEST_DATA']=str(data)
        for script in ['filter_browser.py','language_browser.py']:runpy.run_path(str(ROOT/'tests'/script),run_name='__main__')
        with sync_playwright() as p:
            browser=p.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page(viewport=dict(width=1440,height=1000))
            page.goto('http://127.0.0.1:8884');page.wait_for_selector('#listen:not([hidden])')
            page.screenshot(path=str(ROOT/'build/ai4ay-library.png'))
            page.set_viewport_size(dict(width=390,height=844))
            page.screenshot(path=str(ROOT/'build/ai4ay-library-mobile.png'))
            browser.close()
    finally:server.shutdown();server.server_close();thread.join();jobs.close()
