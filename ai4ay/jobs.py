from pathlib import Path
import base64,copy,json,os,queue,re,secrets,shutil,subprocess,threading
from .storage import AppError,atomic_json,read_json,digest,now
from .processes import ManagedProcess
from .templates import Templates,new_style,midi_bytes

VALID_INSTRUMENT_PROFILES={'auto_diverse','classic_reed_flute','music_box_celesta','baritone_cello_duet','harpsichord_consort','bowed_swell_echo','demoscene_saw_synth','orchestral_journey'}
VALID_SEED_ARCHETYPES={'auto_diverse','fanfare_leap','lyrical_cantilena','baroque_motor_16th','descending_sequence','syncopated_riff','pendulum_pedal_hook','dorian_folk_turn','anacrusis_hornpipe','compound_jig_6_8','pastoral_siciliana_6_8','courtly_waltz_3_4','from_template'}
VALID_STEREO_MODES={'acb','abc','mono'}

class Jobs:
    def __init__(self,root,library,start_worker=True):
        self.root=Path(root);self.library=library;self.directory=library.data/'jobs';self.directory.mkdir(exist_ok=True)
        self.lock=threading.RLock();self.queue=queue.Queue();self.stopping=threading.Event();self.current=None;self.process=None
        self.templates=Templates(self.root,library.data)
        for path in self.directory.glob('*.json'):
            state=read_json(path)
            if state['status']=='running':state.update(status='interrupted',message='Запуск прерван. Можно продолжить.',updatedAt=now());atomic_json(path,state)
            if state['status']=='queued':self.queue.put(state['id'])
        self.thread=threading.Thread(target=self.worker,daemon=True)
        if start_worker:self.thread.start()
    def all(self):return sorted([read_json(p) for p in self.directory.glob('*.json')],key=lambda j:j['id'],reverse=True)
    def with_progress(self,state):
        progress=read_json(self.library.data/('revision-'+state['id'])/'progress.json',{})
        total=state.get('requested',0)
        ready=len(state.get('tracks',[]))
        if state['status']=='done':ready=total
        elif state['status']!='partial' and progress.get('key')=='render_ayumi':ready=min(total,progress.get('completed') or 0)
        return {**state,'progress':{**progress,'ready':ready,'requested':total}}
    @property
    def presets(self):return self.templates.read()['items']
    def get(self,ident):
        if not re.fullmatch(r'\d{3,6}',ident):raise AppError(400,'Некорректный ID задания')
        state=read_json(self.directory/(ident+'.json'))
        if state is None:raise AppError(404,'Задание не найдено')
        return state
    def update(self,ident,**values):
        with self.lock:
            state=self.get(ident);state.update(values,updatedAt=now());atomic_json(self.directory/(ident+'.json'),state);return state
    def submit(self,request):
        model=request.get('model','both');preset=request.get('preset','custom');count=request.get('count',1)
        for key in ['prompt','title','description']:
            if key in request and not isinstance(request[key],str):raise AppError(400,'Ожидается текст: '+key)
        if model not in ['ace','sky','both','heritage'] or type(count)!=int or not 1<=count<=10:raise AppError(400,'Выберите модель и 1–10 вариантов')
        primer=None
        if request.get('primerBase64'):
            if model=='ace' or preset=='all':raise AppError(400,'Для MIDI-зачина выберите SkyTNT и одну тему')
            try:primer=base64.b64decode(request['primerBase64'],validate=True)
            except Exception:raise AppError(400,'Повреждённые MIDI-данные')
            if not 14<=len(primer)<=65536 or primer[:4]!=b'MThd' or int.from_bytes(primer[12:14],'big')&0x8000:raise AppError(400,'Нужен обычный MIDI (до 64 КБ, с метрической сеткой)')
        key=request.get('key');meter=request.get('meter')
        inst_prof=request.get('instrumentProfile')
        seed_arch=request.get('seedArchetype')
        stereo_mode=request.get('stereoMode')
        raw_fps=request.get('frameRate')
        cue_sheet=request.get('cueSheet')
        if key and (not isinstance(key,str) or not re.fullmatch(r'(?:[0-9]|1[01]):(?:major|minor)',key)):raise AppError(400,'Некорректная тональность')
        if meter and meter not in ['4/4','3/4','6/8','2/4']:raise AppError(400,'Некорректный размер')
        if inst_prof and inst_prof not in VALID_INSTRUMENT_PROFILES:raise AppError(400,'Некорректный профиль инструментов')
        if seed_arch and seed_arch not in VALID_SEED_ARCHETYPES:raise AppError(400,'Некорректный тип зачина')
        if stereo_mode and stereo_mode not in VALID_STEREO_MODES:raise AppError(400,'Некорректный стереорежим')
        frame_rate=None
        if raw_fps not in (None,''):
            try:frame_rate=round(float(raw_fps),6)
            except (TypeError,ValueError):raise AppError(400,'Некорректная частота кадров')
            if not 48.0<=frame_rate<=60.5:raise AppError(400,'Некорректная частота кадров')
        if cue_sheet is not None and (not isinstance(cue_sheet,list) or len(cue_sheet)>16 or not all(isinstance(x,dict) for x in cue_sheet)):
            raise AppError(400,'Некорректный сценарий сцен')
        if model=='heritage' and preset in ['custom','all']:
            heritage_items=copy.deepcopy(read_json(self.root/'presets/dizzy_heritage.json')['themes'])
            if preset=='all':selected=heritage_items
            else:
                p=copy.deepcopy(heritage_items[0]);title=request.get('title','Новая мелодия').strip()
                if not 1<=len(title)<=160:raise AppError(400,'Нужны название и музыкальное описание')
                p.update(title=title,brief=request.get('description','').strip()[:10000] or p['brief'],source='dizzy-heritage')
                selected=[p]
        elif preset=='custom':
            prompt=request.get('prompt','').strip();title=request.get('title','Новая мелодия').strip()
            if (model not in ['sky','heritage'] and not 5<=len(prompt)<=3000) or not 1<=len(title)<=160:raise AppError(400,'Нужны название и музыкальное описание')
            p=new_style();p.update(title=title,brief=request.get('description','').strip()[:10000] or prompt,captions=[prompt]);selected=[p]
        elif preset=='all':selected=copy.deepcopy(self.presets)
        else:
            selected=[copy.deepcopy(p) for p in self.presets if p['theme']==preset]
            if not selected:raise AppError(400,'Неизвестный музыкальный зачин')
        if not selected:raise AppError(400,'No saved templates. Create one or import the examples.')
        if len(selected)==1 and model!='ace' and not primer and selected[0].get('primerBase64') and not request.get('clearPrimer'):
            primer=midi_bytes(selected[0]['primerBase64'])
            request={**request,'primerName':selected[0].get('primerName','template.mid')}
        if len(selected)*count*(2 if model=='both' else 1)>40:raise AppError(400,'Не более 40 вариантов за одно задание')
        duration=request.get('duration',30)
        if type(duration)!=int or not 20<=duration<=90:raise AppError(400,'Длительность ACE: 20–90 секунд')
        bpm=request.get('bpm')
        if bpm is not None and (type(bpm)!=int or not 60<=bpm<=180):raise AppError(400,'Темп: 60–180 BPM')
        seed=request.get('seed')
        if seed is None:seed=secrets.randbelow(900_000_000)
        if type(seed)!=int or not 0<=seed<=2_000_000_000:raise AppError(400,'Некорректный seed')
        prompts=[]
        for p in selected:
            for v in range(count):
                item=copy.deepcopy(p)
                if preset!='all':
                    if request.get('title','').strip():item['title']=request['title'].strip()[:160]
                    if 'description' in request:item['brief']=request['description'].strip()[:10000]
                if count>1:item.update(id=p['id']+'-v'+str(v+1),theme=p['theme']+'-v'+str(v+1),title=p['title']+' / '+str(v+1))
                if bpm:item['bpm']=bpm
                if key:
                    pc,mode=key.split(':');pc=int(pc);label=['C','C#','D','Eb','E','F','F#','G','Ab','A','Bb','B'][pc]+' '+mode.title()
                    item.update(root=60+pc,key=label,keyscale=label,scale=[0,2,4,5,7,9,11] if mode=='major' else [0,2,3,5,7,8,10])
                if meter:item['meter']=[int(n) for n in meter.split('/')]
                if inst_prof and (inst_prof!='auto_diverse' or not item.get('instrumentProfile')):item['instrumentProfile']=inst_prof
                if seed_arch and (seed_arch!='auto_diverse' or not item.get('seedArchetype')):item['seedArchetype']=seed_arch
                if frame_rate is not None:item['frameRate']=frame_rate
                if stereo_mode:item['stereoMode']=stereo_mode
                if cue_sheet:item['cueSheet']=copy.deepcopy(cue_sheet)
                if preset!='custom' and request.get('prompt','').strip():
                    if len(selected)>1:raise AppError(400,'Свободный текст задаётся для одной темы')
                    item['captions']=[request['prompt'].strip()[:3000]]
                if model not in ['sky','heritage'] and not item.get('captions',[''])[0].strip():raise AppError(400,'Enter a musical description for ACE')
                if model=='heritage':item['source']='dizzy-heritage'
                if model!='ace' and item.get('primerBase64') and len(selected)>1:
                    item['primerFile']='primer-'+item['theme']+'.mid'
                # The audio must contain the requested phrase before transcription.
                bar=item['meter'][0]*4/item['meter'][1]
                item['targetBars']=min(item.get('targetBars',8),max(2,int(duration*item['bpm']/60/bar)-1))
                prompts.append(item)
        with self.lock:
            ident=str(max([99,*[int(j['id']) for j in self.all()]])+1)
            run=self.library.data/('revision-'+ident);run.mkdir()
            cfg=dict(round=ident,seedBase=seed,duration=duration,stereoMode=stereo_mode or 'acb',prompts=prompts)
            for item in prompts:
                if item.get('primerFile'):(run/item['primerFile']).write_bytes(midi_bytes(item['primerBase64']))
                item.pop('primerBase64',None)
            if primer:
                (run/'primer-input.mid').write_bytes(primer);cfg.update(primerFile='primer-input.mid',primerName=str(request.get('primerName','uploaded.mid'))[:160])
            atomic_json(run/'job-config.json',cfg)
            sources={}
            for folder in ['tools/generation','synthesis']:
                for source in (self.root/folder).iterdir():
                    if source.suffix not in ['.py','.mjs','.js','.json','.txt']:continue
                    relative=source.relative_to(self.root);dest=run/'recipe'/relative;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest);sources[relative.as_posix()]=digest(source)
            atomic_json(run/'recipe/source-receipt.json',dict(capturedAt=now(),files=sources))
            state=dict(id=ident,status='queued',createdAt=now(),updatedAt=now(),model=model,preset=preset,count=count,requested=len(prompts)*(2 if model=='both' else 1),autoQC=request.get('autoQC',True) is not False,config=str((run/'job-config.json').relative_to(self.library.data)),message='В очереди',tracks=[])
            atomic_json(self.directory/(ident+'.json'),state);self.queue.put(ident);return state
    def retry(self,ident):
        with self.lock:
            state=self.get(ident)
            if state['status'] in ['queued','running','done']:raise AppError(409,'Это задание уже выполняется или завершено')
            state=self.update(ident,status='queued',message='Продолжение в очереди',error=None);self.queue.put(ident);return state
    def cancel(self,ident):
        with self.lock:
            state=self.get(ident)
            if state['status'] not in ['queued','running']:return state
            state=self.update(ident,status='cancelled',message='Остановлено; промежуточные файлы сохранены')
            if self.current==ident and self.process and self.process.poll() is None:self.process.terminate()
            return state
    def call(self,ident,args,stage,env,allow_failure=False):
        if self.stopping.is_set() or self.get(ident)['status']=='cancelled':raise InterruptedError()
        self.update(ident,status='running',message=stage)
        progress=self.library.data/('revision-'+ident)/'progress.json'
        atomic_json(progress,dict(key=Path(args[1]).stem,stage=stage,completed=None,total=None,startedAt=now(),updatedAt=now()))
        env=dict(env,AI4AY_PROGRESS=str(progress))
        log=self.library.data/('revision-'+ident)/'job.log'
        with log.open('a',encoding='utf8') as output:
            output.write('\n'+stage+'\n');output.flush()
            self.process=ManagedProcess([str(a) for a in args],cwd=self.root,env=env,stdout=output,stderr=subprocess.STDOUT)
            code=self.process.wait();self.process=None
        if self.stopping.is_set() or self.get(ident)['status']=='cancelled':raise InterruptedError()
        if code and not allow_failure:raise RuntimeError(f'{stage}: процесс завершился с кодом {code}; подробности в журнале')
        return code
    def execute(self,ident):
        state=self.get(ident);run=self.library.data/('revision-'+ident);cfg=read_json(run/'job-config.json')
        env=dict(os.environ,AI4AY_DATA=str(self.library.data),PYTHONUTF8='1',MUSIC_BUILD_SOURCE=str(run/'generated'),MUSIC_BUILD_DEST=str(run/'public'),MUSIC_PUBLISH_FAILED='0' if state['autoQC'] else '1',AI4AY_STEREO_MODE=str(cfg.get('stereoMode') or 'acb'))
        py=lambda model:self.root/('.venv-'+model)/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
        script=lambda name:self.root/'tools/generation'/name
        if state['model'] in ['ace','both']:
            pending=cfg
            for attempt in range(3 if state['autoQC'] else 1):
                config=run/f'ace-attempt-{attempt+1}.json';atomic_json(config,pending)
                self.call(ident,[py('ace'),script('generate_ace.py'),'--config',config],f'ACE: генерация, попытка {attempt+1}',env)
                self.call(ident,[py('ace'),script('transcribe_basic_pitch.py'),'--round',ident],'Распознавание нот ACE',env)
                self.call(ident,[py('ace'),script('transcribe_ace.py'),'--round',ident],'Аранжировка ACE',env)
                failed=[]
                for p in pending['prompts']:
                    record=read_json(run/'generated'/f'r{ident}-{p["id"]}-1.json',{})
                    if not record.get('reviewQC',{}).get('pass'):failed.append(p)
                if not failed or not state['autoQC']:break
                pending=copy.deepcopy(cfg);pending['seedBase']=cfg['seedBase']+(attempt+1)*50000;pending['prompts']=[]
                for p in failed:
                    p=copy.deepcopy(p);p['id']=re.sub(r'-retry\d+$','',p['id'])+'-retry'+str(attempt+2);pending['prompts'].append(p)
        if state['model'] in ['sky','both','heritage']:
            self.call(ident,[py('sky'),script('generate_sky_batch.py'),'--config',run/'job-config.json','--max-attempts','12'],'SkyTNT: генерация и отбор',env,allow_failure=True)
        generated=run/'generated'
        if not generated.exists() or not list(generated.glob('*.json')):raise RuntimeError('Генерация не дала пригодных результатов. Подробности в журнале.')
        node=self.root/'.runtime'/('node.exe' if os.name=='nt' else 'node')
        self.call(ident,[node,script('build_audio.mjs')],'Сборка MIDI, YM и WAV',env)
        self.call(ident,[node,script('render_ayumi.mjs')],'Рендер AY',env)
        manifest=read_json(run/'public/manifest.json')
        if not manifest['tracks']:raise RuntimeError('Ни один вариант не прошёл выбранные проверки. Исходники сохранены; можно повторить или создать задание без автоотбора.')
        for track in manifest['tracks']:
            if not track.get('files',{}).get('ayumi'):raise RuntimeError('Не собран AY-файл')
            track['jobId']=ident
        if self.stopping.is_set() or self.get(ident)['status']=='cancelled':raise InterruptedError()
        self.update(ident,message='Добавление треков в библиотеку')
        ids=self.library.publish(manifest,run/'public',ident)
        total=len(manifest['tracks']);self.update(ident,status='done' if total>=state['requested'] else 'partial',message=f'Готово {total} из {state["requested"]}',tracks=[t['id'] for t in manifest['tracks']],publishedIds=ids)
    def worker(self):
        while not self.stopping.is_set():
            try:ident=self.queue.get(timeout=.5)
            except queue.Empty:continue
            if self.get(ident)['status']!='queued':continue
            self.current=ident
            try:self.execute(ident)
            except InterruptedError:
                if self.get(ident)['status']!='cancelled':self.update(ident,status='interrupted',message='Запуск прерван; можно продолжить')
            except Exception as error:self.update(ident,status='failed',message='Не удалось завершить задание',error=str(error))
            finally:self.current=None
    def close(self):
        self.stopping.set()
        if self.process and self.process.poll() is None:self.process.terminate()
        if self.thread.is_alive():self.thread.join(timeout=10)
