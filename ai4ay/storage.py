from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,re,threading,uuid

def now():return datetime.now(timezone.utc).isoformat()
def read_json(path,default=None):
    if not path.exists():return default
    return json.loads(path.read_text(encoding='utf8'))
def atomic_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        with temporary.open('w',encoding='utf8') as f:json.dump(value,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(temporary,path)
    finally:temporary.unlink(missing_ok=True)
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

class AppError(Exception):
    def __init__(self,status,message):super().__init__(message);self.status=status

class Library:
    def __init__(self,data):
        self.data=Path(data).resolve();self.public=self.data/'public';self.public.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock()
        self.manifest_path=self.public/'manifest.json';self.feedback_path=self.data/'feedback.json'
        if not self.manifest_path.exists():atomic_json(self.manifest_path,dict(format='ai4ay-library',version=1,batch='ai4ay-'+uuid.uuid4().hex,tracks=[]))
        if not self.feedback_path.exists():atomic_json(self.feedback_path,dict(format='ai4ay-feedback',version=1,batch=self.manifest()['batch'],tracks={}))
        if self.feedback()['batch']!=self.manifest()['batch']:raise ValueError('Library/review identity mismatch')
    def manifest(self):return read_json(self.manifest_path)
    def feedback(self):return read_json(self.feedback_path)
    def track(self,ident):
        track=next((t for t in self.manifest()['tracks'] if t['id']==ident),None)
        if not track:raise AppError(404,'Неизвестный трек')
        return track
    def safe_file(self,relative,base=None):
        root=(base or self.data).resolve();path=(root/relative).resolve()
        if not path.is_relative_to(root):raise AppError(400,'Недопустимый путь')
        return path
    def save_review(self,ident,value):
        with self.lock:
            self.track(ident);state=self.feedback()
            if value.get('batch')!=state['batch']:raise AppError(400,'Другая библиотека')
            if value.get('decision') not in ['', 'keep','revise','reject'] or type(value.get('rating'))!=int or not 0<=value['rating']<=5 or not isinstance(value.get('comment'),str) or len(value['comment'])>10000 or type(value.get('revision'))!=int:raise AppError(400,'Некорректный отзыв')
            old=state['tracks'].get(ident,{})
            if old and all(old.get(k)==value[k] for k in ['decision','rating','comment']):return old
            if value['revision']!=old.get('revision',0):raise AppError(409,'Отзыв изменён в другой вкладке. Ваш текст сохранён локально.')
            result={k:value[k] for k in ['decision','rating','comment']};result.update(revision=value['revision']+1,updatedAt=now());state['tracks'][ident]=result
            atomic_json(self.feedback_path,state)
            with (self.data/'feedback-history.ndjson').open('a',encoding='utf8') as f:f.write(json.dumps(dict(id=ident,batch=state['batch'],**result),ensure_ascii=False)+'\n')
            return result
    def annotation(self,ident):
        self.track(ident);return read_json(self.data/'descriptions.json',{}).get(ident,dict(description='',revision=0))
    def save_annotation(self,ident,value):
        with self.lock:
            self.track(ident);state=read_json(self.data/'descriptions.json',{});old=state.get(ident,dict(revision=0))
            if not isinstance(value.get('description'),str) or len(value['description'])>20000:raise AppError(400,'Некорректное описание')
            if value['description']==old.get('description'):return old
            if value.get('revision')!=old['revision']:raise AppError(409,'Описание уже изменено. Обновите страницу.')
            result=dict(description=value['description'],revision=old['revision']+1,updatedAt=now());state[ident]=result;atomic_json(self.data/'descriptions.json',state);return result
    def publish(self,manifest,source,round_id):
        """Append-only identities and bytes; reviews never participate in a rebuild."""
        with self.lock:
            existing=self.manifest();old={t['id']:t for t in existing['tracks']};fresh=[]
            for track in manifest['tracks']:
                for name in track['files'].values():
                    if Path(name).name!=name:raise ValueError('Invalid media filename')
                    src=Path(source)/name;dst=self.public/name
                    if dst.exists():
                        if digest(src)!=digest(dst):raise ValueError('Refusing to overwrite reviewed media: '+name)
                    else:
                        import shutil
                        shutil.copy2(src,dst)
                if track['id'] not in old:track['round']=str(round_id);fresh.append(track)
            existing['tracks']=[*fresh,*existing['tracks']];existing.update(defaultSource='round-'+str(round_id),updatedAt=now())
            atomic_json(self.manifest_path,existing);return [t['id'] for t in fresh]
    def artifacts(self,track):
        """Find the exact generation and intermediate files behind one stable ID."""
        ident=track['id'];result=[]
        if ident.startswith('r') and '-' in ident and ident.split('-')[0][1:].isdigit():
            r=ident.split('-')[0][1:];run=self.data/('revision-'+r.zfill(2));raw=run/'generated'/(ident+'.json')
        else:run=self.data;raw=run/'generated'/(ident+'.json')
        if raw.exists():
            result.append(('generation/'+raw.name,raw));record=read_json(raw)
            if track['source']=='ace-step':
                stem=ident.split('-',1)[1];folder=run/'ace-audio'
                for path in folder.glob(stem+'*'):
                    if path.is_file() and (path.name==stem+'.json' or path.name.startswith(stem+'-')) and path.suffix!='.wav':result.append(('intermediates/'+path.name,path))
            elif (run/'trials').exists():
                for path in (run/'trials').glob('*.json'):
                    candidate=read_json(path)
                    if candidate.get('seed')==record.get('seed'):
                        result.append(('intermediates/'+path.name,path))
                        if path.with_suffix('.mid').exists():result.append(('intermediates/'+path.with_suffix('.mid').name,path.with_suffix('.mid')))
            config=run/'job-config.json'
            if config.exists():result.append(('generation/job-config.json',config))
            for name in ['sky-generation-audit.json','ace-transcription-report.json','job.log','primer-input.mid']:
                if (run/name).is_file():result.append(('generation/'+name,run/name))
            for path in run.glob('primer-*.mid'):result.append(('generation/'+path.name,path))
            for path in run.glob('ace-attempt-*.json'):result.append(('generation/'+path.name,path))
            for path in (run/'recipe').rglob('*'):
                if path.is_file():result.append(('generation/recipe/'+path.relative_to(run/'recipe').as_posix(),path))
            for path in (run/'trials').glob(ident+'-*.json'):
                for candidate in [path,path.with_suffix('.mid')]:
                    if candidate.exists():result.append(('attempts/'+candidate.name,candidate))
            if track['source']=='ace-step':
                # Include rejected ACE attempts for this same musical request too.
                base=re.sub(r'-retry\d+(?=-\d+$)','',ident.split('-',1)[1]).rsplit('-',1)[0]
                for path in (run/'ace-audio').glob('*.json'):
                    if re.sub(r'-retry\d+(?=-\d+$)','',path.stem).rsplit('-',1)[0]!=base:continue
                    for candidate in (run/'ace-audio').glob(path.stem+'*'):
                        if candidate.is_file():result.append(('attempts/'+candidate.name,candidate))
        return result
