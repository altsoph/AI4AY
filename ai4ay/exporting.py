from pathlib import Path
import hashlib,json,os,subprocess,threading,uuid,zipfile
from .storage import AppError,atomic_json,digest,now

class Exporter:
    def __init__(self,root,library):
        self.root=Path(root);self.library=library;self.directory=library.data/'exports';self.directory.mkdir(exist_ok=True);self.lock=threading.Lock()
        self.ffmpeg=self.root/'.runtime'/('ffmpeg.exe' if os.name=='nt' else 'ffmpeg')
    def description(self,track):
        value=self.library.annotation(track['id'])
        return value['description'].strip() or track.get('brief','')
    def mp3(self,ident,mode,description=None):
        track=self.library.track(ident)
        if mode not in ['original','ayumi','lead','audio'] or mode not in track['files']:raise AppError(400,'Этот режим недоступен')
        source=self.library.safe_file(track['files'][mode],self.library.public)
        if description is None:description=self.description(track)
        key=hashlib.sha256((digest(source)+description+track['title']+track['model']).encode()).hexdigest()[:16]
        out=self.directory/(ident+'-'+mode+'-'+key+'.mp3')
        with self.lock:
            if out.exists():return out
            temp=out.with_name(out.stem+'.tmp.mp3')
            try:
                result=subprocess.run([str(self.ffmpeg),'-nostdin','-hide_banner','-loglevel','error','-y','-i',str(source),'-codec:a','libmp3lame','-q:a','2','-id3v2_version','3','-metadata','title='+track['title'],'-metadata','artist='+track['model'],'-metadata','comment='+description,str(temp)],capture_output=True,timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                if result.returncode:raise AppError(500,'MP3: '+result.stderr.decode('utf8',errors='replace')[-1000:])
                os.replace(temp,out)
            finally:temp.unlink(missing_ok=True)
        return out
    def archive(self,ids):
        if not isinstance(ids,list) or not ids or len(ids)>200 or not all(isinstance(i,str) for i in ids) or len(set(ids))!=len(ids):raise AppError(400,'Выберите от 1 до 200 разных треков')
        tracks=[self.library.track(ident) for ident in ids];feedback=self.library.feedback();out=self.directory/('ai4ay-'+uuid.uuid4().hex[:12]+'.zip');temp=out.with_suffix('.tmp')
        annotations={ident:self.library.annotation(ident) for ident in ids}
        all_hashes={};exported=[]
        def encoded(value):return json.dumps(value,ensure_ascii=False,indent=2).encode('utf8')
        try:
            with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
                def add_bytes(name,content):z.writestr(name,content);all_hashes[name]=hashlib.sha256(content).hexdigest()
                def add_file(name,path):
                    if name in all_hashes:return
                    z.write(path,name);all_hashes[name]=digest(path)
                for folder in ['tools/generation','presets','synthesis','ai4ay','licenses']:
                    for path in (self.root/folder).iterdir():
                        if path.suffix in ['.py','.mjs','.js','.json','.txt']:add_file('reproduce/'+folder+'/'+path.name,path)
                for name in ['README.md','README.ru.md','THIRD_PARTY.md','LICENSE','main.py','bootstrap.py','package.json']:
                    if (self.root/name).exists():add_file('reproduce/'+name,self.root/name)
                for name in ['model/provenance.json','ace/model-provenance.json']:
                    if (self.library.data/name).exists():add_file('reproduce/model-receipts/'+name,self.library.data/name)
                for track in tracks:
                    ident=track['id'];prefix=ident+'/';description=annotations[ident]['description'].strip() or track.get('brief','');review=feedback['tracks'].get(ident,{})
                    add_bytes(prefix+'track.json',encoded(track));add_bytes(prefix+'description.md',('# '+track['title']+'\n\n'+description+'\n').encode('utf8'))
                    add_bytes(prefix+'review.json',encoded(review));add_bytes(prefix+'description-edit.json',encoded(annotations[ident]))
                    prompt=track.get('promptCaption') or 'SkyTNT receives the MIDI primer, not this descriptive text.\n\n'+track.get('brief','')
                    add_bytes(prefix+'prompt.txt',prompt.encode('utf8'))
                    add_bytes(prefix+'auto-evaluation.json',encoded(dict(reviewQC=track.get('reviewQC'),transcription=track.get('transcription'),audioChecks=track.get('stats'),cadenceEdits=track.get('cadenceEdits'))))
                    add_bytes(prefix+'provenance.json',encoded(dict(model=track.get('model'),modelRevision=track.get('modelRevision'),codeRevision=track.get('codeRevision'),seed=track.get('seed'),sampler=track.get('sampler'),ayumi=track.get('ayumi'),tool='AI4AY',exportedAt=now())))
                    for role,name in track['files'].items():add_file(prefix+'media/'+name,self.library.safe_file(name,self.library.public))
                    for mode in ['original','ayumi','lead','audio']:
                        if mode in track['files']:add_file(prefix+'media/'+ident+'-'+mode+'.mp3',self.mp3(ident,mode,description))
                    for name,path in self.library.artifacts(track):add_file(prefix+name,path)
                    exported.append(dict(id=ident,title=track['title'],description=description,review=review))
                add_bytes('catalog.json',encoded(dict(format='ai4ay-export',version=1,exportedAt=now(),tracks=exported)))
                add_bytes('README.txt',('AI4AY export\nEach track includes media, descriptions, generation inputs, provenance, internal checks and review.\nOriginal model weights are identified by revision; they are not audio assets.\nSHA256SUMS.json covers every other archive member.\n').encode())
                z.writestr('SHA256SUMS.json',encoded(all_hashes))
            os.replace(temp,out)
        finally:temp.unlink(missing_ok=True)
        return out
