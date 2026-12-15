from pathlib import Path
import json,os,sys,tempfile,time,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ai4ay.storage import Library,AppError,atomic_json
from ai4ay.jobs import Jobs
from ai4ay.processes import ManagedProcess

ROOT=Path(__file__).resolve().parents[1]

class DurableState(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.library=Library(self.tmp.name)
        m=self.library.manifest();m['tracks']=[dict(id='track',files={},title='test')];atomic_json(self.library.manifest_path,m)
    def tearDown(self):self.tmp.cleanup()
    def test_reviews_conflict_and_reload(self):
        value=dict(batch=self.library.manifest()['batch'],decision='keep',rating=4,comment='hello',revision=0)
        saved=self.library.save_review('track',value)
        self.assertEqual(self.library.save_review('track',value),saved)
        with self.assertRaises(AppError) as caught:self.library.save_review('track',dict(value,comment='stale'))
        self.assertEqual(caught.exception.status,409)
        self.assertEqual(Library(self.tmp.name).feedback()['tracks']['track'],saved)
        self.assertEqual(len((self.library.data/'feedback-history.ndjson').read_text().splitlines()),1)
    def test_description_revision(self):
        value=self.library.save_annotation('track',dict(description='new',revision=0))
        self.assertEqual(value['revision'],1)
        self.assertEqual(self.library.save_annotation('track',dict(description='new',revision=0)),value)
        with self.assertRaises(AppError):self.library.save_annotation('track',dict(description='old',revision=0))
    def test_append_refuses_changed_media(self):
        source=self.library.data/'source';source.mkdir();(source/'sample.mid').write_bytes(b'original')
        m=dict(tracks=[dict(id='new',files=dict(midi='sample.mid'))])
        self.library.publish(m,source,'100');(source/'sample.mid').write_bytes(b'changed')
        with self.assertRaises(ValueError):self.library.publish(m,source,'100')
        self.assertEqual((self.library.public/'sample.mid').read_bytes(),b'original')
        self.assertEqual(len(self.library.manifest()['tracks']),2)
    def test_job_lifecycle(self):
        jobs=Jobs(ROOT,self.library,start_worker=False)
        try:
            jobs.templates.import_examples(0)
            state=jobs.submit(dict(model='both',preset='garden-dance',count=1))
            self.assertEqual(state['requested'],2)
            self.assertEqual(jobs.cancel(state['id'])['status'],'cancelled')
            self.assertEqual(jobs.retry(state['id'])['status'],'queued')
            with self.assertRaises(AppError):jobs.retry(state['id'])
            jobs.update(state['id'],status='running')
            recovered=Jobs(ROOT,self.library,start_worker=False)
            self.assertEqual(recovered.get(state['id'])['status'],'interrupted');recovered.close()
            with self.assertRaises(AppError):jobs.submit(dict(model='both',preset='all',count=3))
        finally:jobs.close()
    def test_free_theme_and_template_snapshot(self):
        jobs=Jobs(ROOT,self.library,start_worker=False)
        try:
            self.assertEqual(jobs.presets,[])
            first=jobs.submit(dict(model='both',title='Space harbour',prompt='A slow piano melody with long rests',description='My own setting'))
            config=self.library.data/first['config']
            frozen=config.read_bytes()
            self.assertEqual(json.loads(frozen)['prompts'][0]['title'],'Space harbour')
            templates=jobs.templates.save(dict(revision=0,title='Space harbour',prompt='A slow piano melody',bpm=87,key='3:minor',meter='3/4'))
            ident=templates['saved']
            self.assertEqual(jobs.presets[0]['bpm'],87)
            self.assertEqual(Jobs(ROOT,self.library,start_worker=False).presets[0]['theme'],ident)
            with self.assertRaises(AppError):jobs.templates.save(dict(revision=0,title='Stale',prompt='Wrong'),ident)
            jobs.templates.save(dict(revision=1,title='Changed',prompt='Different melody'),ident)
            jobs.templates.delete(ident,2)
            self.assertEqual(jobs.presets,[])
            self.assertEqual(config.read_bytes(),frozen)
            sky=jobs.submit(dict(model='sky',title='My melody',instrumentProfile='harpsichord_consort',seedArchetype='baroque_motor_16th'))
            self.assertEqual(sky['requested'],1)
            sky_cfg=json.loads((self.library.data/sky['config']).read_text(encoding='utf8'))
            self.assertEqual(sky_cfg['prompts'][0]['instrumentProfile'],'harpsichord_consort')
            self.assertEqual(sky_cfg['prompts'][0]['seedArchetype'],'baroque_motor_16th')
            with self.assertRaises(AppError):jobs.submit(dict(model='sky',title='Bad',instrumentProfile='nonexistent'))
        finally:jobs.close()
    def test_child_group_stop(self):
        marker=Path(self.tmp.name)/'child-survived'
        code="import time;from pathlib import Path;time.sleep(2);Path("+repr(str(marker))+").write_text('bad')"
        parent="import subprocess,sys,time;subprocess.Popen([sys.executable,'-c',"+repr(code)+"]);time.sleep(10)"
        p=ManagedProcess([sys.executable,'-c',parent]);time.sleep(.4);p.terminate();p.wait();time.sleep(2.2)
        self.assertFalse(marker.exists(),'grandchild survived cancellation')

if __name__=='__main__':unittest.main()
