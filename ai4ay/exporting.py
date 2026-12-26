from pathlib import Path
import hashlib,json,os,subprocess,threading,uuid,zipfile
from .storage import AppError,atomic_json,digest,now,read_json
from .zx_export import build_cues_fallback,generate_z80_player_asm,parse_ym_bytes,validate_vt2,ym_to_ayz,ym_to_vt2

class Exporter:
    def __init__(self,root,library):
        self.root=Path(root);self.library=library;self.directory=library.data/'exports';self.directory.mkdir(exist_ok=True);self.lock=threading.Lock()
        self.ffmpeg=self.root/'.runtime'/('ffmpeg.exe' if os.name=='nt' else 'ffmpeg')
    def description(self,track):
        value=self.library.annotation(track['id'])
        return value['description'].strip() or track.get('brief','')
    def _zx_artifacts(self,track):
        if 'ym' not in track.get('files',{}):return None
        ym_path=self.library.safe_file(track['files']['ym'],self.library.public)
        song=parse_ym_bytes(ym_path.read_bytes())
        meter_raw=track.get('meter','4/4')
        meter=tuple(int(x) for x in meter_raw.split('/',1)) if isinstance(meter_raw,str) and '/' in meter_raw else (4,4)
        bpm=float(track.get('bpm') or 120.0)
        vt2_text=ym_to_vt2(song,title=track.get('title',track['id']),author='AI4AY',bpm=bpm,meter=meter)
        validate_vt2(vt2_text)
        cues=None
        if 'cues' in track.get('files',{}):
            cues_path=self.library.safe_file(track['files']['cues'],self.library.public)
            if cues_path.exists():cues=read_json(cues_path)
        if not cues:
            cues=build_cues_fallback(song,bpm=bpm,meter=meter_raw,form_summary=track.get('formSummary',''))
        fps=float(cues.get('frameRate') or track.get('frameRate') or song.get('rate') or 50.0)
        ayz_bytes=ym_to_ayz(song,cues=cues)
        asm_text=generate_z80_player_asm(track['id']+'.ayz',title=track.get('title',track['id']),frame_rate=fps)
        return dict(vt2=vt2_text.encode('utf8'),ayz=ayz_bytes,asm=asm_text.encode('utf8'),cues=json.dumps(cues,ensure_ascii=False,indent=2).encode('utf8'))
    def vt2(self,ident):
        track=self.library.track(ident)
        if 'ym' not in track.get('files',{}):raise AppError(400,'Этот режим недоступен')
        ym_path=self.library.safe_file(track['files']['ym'],self.library.public)
        key=hashlib.sha256((digest(ym_path)+track.get('title','')).encode()).hexdigest()[:12]
        out=self.directory/(ident+'-'+key+'.vt2')
        with self.lock:
            if out.exists():return out
            art=self._zx_artifacts(track)
            temp=out.with_suffix('.tmp')
            try:temp.write_bytes(art['vt2']);os.replace(temp,out)
            finally:temp.unlink(missing_ok=True)
        return out
    def z80(self,ident):
        track=self.library.track(ident)
        if 'ym' not in track.get('files',{}):raise AppError(400,'Этот режим недоступен')
        ym_path=self.library.safe_file(track['files']['ym'],self.library.public)
        key=hashlib.sha256((digest(ym_path)+track.get('title','')).encode()).hexdigest()[:12]
        out=self.directory/(ident+'-z80-'+key+'.zip')
        with self.lock:
            if out.exists():return out
            art=self._zx_artifacts(track)
            temp=out.with_suffix('.tmp')
            try:
                with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
                    z.writestr(ident+'.ayz',art['ayz'])
                    z.writestr(ident+'_z80_player.asm',art['asm'])
                    z.writestr(ident+'.vt2',art['vt2'])
                    z.writestr(ident+'_cues.json',art['cues'])
                    z.writestr('README_ZX.txt',(f'AI4AY ZX Spectrum hardware bundle for {ident}\n- {ident}.ayz: lossless compact AYZ1 register stream ({len(art["ayz"])} bytes)\n- {ident}_z80_player.asm: sjasmplus/pasmo IM1/IM2 Z80 player with beat/bar/chapter sync flags\n- {ident}.vt2: Vortex Tracker II module (PT3.7 compatible)\n- {ident}_cues.json: frame-accurate beat and chapter cue sheet\n').encode('utf8'))
                os.replace(temp,out)
            finally:temp.unlink(missing_ok=True)
        return out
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
                    zx_art=self._zx_artifacts(track)
                    if zx_art:
                        add_bytes(prefix+'zx/'+ident+'.vt2',zx_art['vt2'])
                        add_bytes(prefix+'zx/'+ident+'.ayz',zx_art['ayz'])
                        add_bytes(prefix+'zx/'+ident+'_z80_player.asm',zx_art['asm'])
                        add_bytes(prefix+'zx/'+ident+'_cues.json',zx_art['cues'])
                    for name,path in self.library.artifacts(track):add_file(prefix+name,path)
                    exported.append(dict(id=ident,title=track['title'],description=description,review=review))
                add_bytes('catalog.json',encoded(dict(format='ai4ay-export',version=1,exportedAt=now(),tracks=exported)))
                add_bytes('README.txt',('AI4AY export\nEach track includes media, descriptions, generation inputs, provenance, internal checks and review.\nOriginal model weights are identified by revision; they are not audio assets.\nSHA256SUMS.json covers every other archive member.\n').encode())
                z.writestr('SHA256SUMS.json',encoded(all_hashes))
            os.replace(temp,out)
        finally:temp.unlink(missing_ok=True)
        return out
