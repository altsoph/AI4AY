import {t,ui,getLanguage} from './ai4ay.js';
const $=id=>document.getElementById(id);
const api=async(path,method='GET',body)=>{const response=await fetch(path,{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});const value=await response.json();if(!response.ok)throw Error(value.error||response.statusText);return value;};
const message=(id,text,error=false)=>{ui($(id),text);$(id).classList.toggle('error',error);};
let presets=[],selectedTrack=null,jobSnapshot='',descriptionSaving=false,descriptionTimer;
const descriptionCache=new Map(),dirtyDescriptions=new Set(),descriptionErrors=new Map();
let exportSelection=new Set();try{exportSelection=new Set(JSON.parse(localStorage.getItem('ai4ay:export-selection')||'[]'));}catch{}
function saveSelection(){try{localStorage.setItem('ai4ay:export-selection',JSON.stringify([...exportSelection]));}catch{}ui($('export-count'),()=>t(String(exportSelection.size)));$('export-selected').disabled=!exportSelection.size;if(selectedTrack)$('include-export').checked=exportSelection.has(selectedTrack.id);}
let templateRevision=0;
function syncForm(load=false){
 const model=$('gen-model').value,custom=$('gen-preset').value==='custom',all=$('gen-preset').value==='all';
 const symbolic=model==='sky'||model==='heritage';
 $('gen-prompt-wrap').hidden=all||symbolic;$('gen-title-wrap').hidden=all;$('gen-description-wrap').hidden=all;$('gen-duration').disabled=symbolic;
 $('gen-midi-wrap').hidden=model==='ace'||model==='heritage'||all;
 ui($('gen-explanation'),()=>t(model==='ace'?'ACE получает музыкальное описание. Исходная запись и адаптация в AY сохраняются отдельно.':'SkyTNT продолжает MIDI, а не текст. Без своего MIDI используется нейтральный зачин или ноты шаблона.'));
 const preset=presets.find(p=>p.theme===$('gen-preset').value);
 if(load&&preset){$('gen-prompt').value=preset.captions[0];$('gen-title').value=preset.title;$('gen-title').dataset.i18nDirty='true';$('gen-description').value=preset.brief;$('gen-bpm').value=preset.bpm;$('gen-meter').value=preset.meter.join('/');$('gen-key').value=(preset.root%12)+':'+(preset.scale[2]===3?'minor':'major');if($('gen-profile'))$('gen-profile').value=preset.instrumentProfile||'auto_diverse';if($('gen-archetype'))$('gen-archetype').value=preset.seedArchetype||'auto_diverse';if($('gen-framerate'))$('gen-framerate').value=String(preset.frameRate||'50');if($('gen-stereo'))$('gen-stereo').value=preset.stereoMode||'acb';$('gen-midi').value='';$('clear-primer').checked=false;}
 $('template-update').disabled=!preset;$('template-delete').disabled=!preset;$('template-new').disabled=all;
 $('clear-primer-wrap').hidden=!preset?.primerBase64||all;
 ui($('gen-primer-status'),()=>preset?.primerName?t('Сохранённый MIDI: {name}',{name:preset.primerName}):'');
}
function form(){return {model:$('gen-model').value,preset:$('gen-preset').value,count:Number($('gen-count').value),duration:Number($('gen-duration').value),bpm:$('gen-bpm').value?Number($('gen-bpm').value):null,key:$('gen-key').value,meter:$('gen-meter').value,instrumentProfile:$('gen-profile')?$('gen-profile').value:'auto_diverse',seedArchetype:$('gen-archetype')?$('gen-archetype').value:'auto_diverse',frameRate:$('gen-framerate')?Number($('gen-framerate').value):50,stereoMode:$('gen-stereo')?$('gen-stereo').value:'acb',seed:$('gen-seed').value?Number($('gen-seed').value):null,prompt:$('gen-prompt-wrap').hidden?'':$('gen-prompt').value,title:$('gen-title').value,description:$('gen-description').value,clearPrimer:$('clear-primer').checked,autoQC:$('gen-qc').checked};}
$('generator-form').addEventListener('submit',async e=>{e.preventDefault();$('generate').disabled=true;try{const request=form();try{localStorage.setItem('ai4ay:last-generation',JSON.stringify(request));}catch{}const file=$('gen-midi-wrap').hidden?null:$('gen-midi').files[0];if(file){if(file.size>65536)throw Error('MIDI должен быть не больше 64 КБ.');const bytes=new Uint8Array(await file.arrayBuffer());request.primerBase64=btoa(String.fromCharCode(...bytes));request.primerName=file.name;}const job=await api('/api/jobs','POST',request);message('generation-status',`Задание ${job.id} добавлено в очередь: ${job.requested} вариантов.`);$('jobs-panel').open=true;await pollJobs();}catch(error){message('generation-status',error.message,true);}finally{$('generate').disabled=false;}});
function rememberDraft(){try{localStorage.setItem('ai4ay:last-generation',JSON.stringify({...form(),prompt:$('gen-prompt').value}));}catch{}}
$('gen-model').addEventListener('change',()=>{syncForm();rememberDraft();});
$('gen-preset').addEventListener('change',()=>{syncForm(true);rememberDraft();});
function templateOptions(state,selected=$('gen-preset').value){
 presets=state.items;templateRevision=state.revision;$('gen-preset').replaceChildren();
 for(const [value,label] of [['custom','Без шаблона'],...presets.map(p=>[p.theme,p.title]),...(presets.length?[['all','Все сохранённые шаблоны']]:[])]){const option=document.createElement('option');option.value=value;if(value==='custom'||value==='all')ui(option,label);else option.textContent=label;$('gen-preset').append(option);}
 $('gen-preset').value=[...$('gen-preset').options].some(o=>o.value===selected)?selected:'custom';syncForm();
}
async function templateAction(action){
 try{
  let state;
  if(action==='reload')state=await api('/api/templates');
  else if(action==='examples')state=await api('/api/templates/examples','POST',{revision:templateRevision});
  else if(action==='delete'){
   if(!confirm(t('Удалить выбранный шаблон? Готовые треки и задания сохранятся.')))return;
   state=await api('/api/templates/'+$('gen-preset').value+'/delete','POST',{revision:templateRevision});
  }else{
   const request={...form(),prompt:$('gen-prompt').value,revision:templateRevision};const file=$('gen-midi').files[0];
   if(file){if(file.size>65536)throw Error('MIDI должен быть не больше 64 КБ.');request.primerBase64=btoa(String.fromCharCode(...new Uint8Array(await file.arrayBuffer())));request.primerName=file.name;}
   state=await api('/api/templates'+(action==='update'?'/'+$('gen-preset').value:''),action==='update'?'PUT':'POST',request);
  }
  templateOptions(state,state.saved||$('gen-preset').value);rememberDraft();message('template-status','Шаблоны сохранены');
 }catch(e){message('template-status',e.message,true);}
}
for(const action of ['new','update','delete','examples','reload'])$('template-'+action).addEventListener('click',()=>templateAction(action));
$('generator-form').addEventListener('input',rememberDraft);
function showProgress(container,job,heading=false){
 if(!container.firstChild){
  for(const [tag,cls] of [['div','progress-heading'],['progress','progress-meter'],['div','progress-count'],['div','progress-detail']]){const node=document.createElement(tag);node.className=cls;container.append(node);}
 }
 const p=job.progress||{},terminal=['done','partial'].includes(job.status),waiting=job.status==='queued';
 const total=terminal?job.requested:p.total,done=terminal?(job.tracks?.length||0):p.completed;
 const ready=p.ready??job.tracks?.length??0,bar=container.querySelector('progress');
 const known=Number.isFinite(total)&&total>0&&Number.isFinite(done);
 if(waiting){bar.max=1;bar.value=0;}else if(known){bar.max=total;bar.value=Math.max(0,Math.min(done,total));}else if(job.status==='running'){bar.removeAttribute('value');bar.max=1;}else{bar.max=1;bar.value=0;}
 container.dataset.status=job.status;bar.setAttribute('aria-busy',String(job.status==='running'));
 ui(bar,'Прогресс генерации',{},'aria-label');
 const title=container.querySelector('.progress-heading');title.hidden=!heading;
 ui(title,()=>`#${job.id} · ${{ace:'ACE',sky:'SkyTNT',both:'ACE + SkyTNT',heritage:'Dizzy DNA'}[job.model]||job.model} · ${t(job.message)}`);
 ui(container.querySelector('.progress-count'),()=>[
  !terminal&&!waiting&&known?t('Обработано на этапе: {done} / {total}',{done,total}):'',
  t('Подготовлено треков: {ready} / {total}',{ready,total:job.requested})
 ].filter(Boolean).join(' · '));
 ui(container.querySelector('.progress-detail'),()=>job.status==='running'?[
  t(p.activity||''),p.item||'',p.attempt?t('Попытка {n}',{n:p.attempt}):'',p.events!=null?t('Событий: {n}',{n:p.events}):''
 ].filter(Boolean).join(' · '):'');
}
async function pollJobs(){
 try{
  const jobs=await api('/api/jobs');
  // Compatibility with a server already running before structured progress was added.
  for(const job of jobs.filter(j=>j.status==='running'&&!j.progress))try{
   const log=await api(`/api/jobs/${job.id}/log`),line=log.text.split(/\r?\n/).reverse().find(s=>s.startsWith('AI4AY_PROGRESS '));
   if(line){const progress=JSON.parse(line.slice(15));
    const expected=[['ACE:','generate_ace'],['Распознавание нот ACE','transcribe_basic_pitch'],['Аранжировка ACE','transcribe_ace'],['SkyTNT:','generate_sky_batch'],['Сборка MIDI','build_audio'],['Рендер AY','render_ayumi']].find(([message])=>job.message.startsWith(message))?.[1];
    if(progress.key===expected&&Date.parse(progress.updatedAt)>=Date.parse(job.updatedAt||0))job.progress={...progress,ready:progress.key==='render_ayumi'?progress.completed||0:job.tracks?.length||0,requested:job.requested};
   }
  }catch{}
  const signature=JSON.stringify(jobs.map(({progress,...job})=>job));
  const current=jobs.find(j=>j.status==='running')||jobs.find(j=>j.status==='queued')||jobs[0];
  $('active-job-progress').hidden=!current;if(current)showProgress($('active-job-progress'),current,true);
  if(signature===jobSnapshot){for(const job of jobs.slice(0,20)){const node=$('jobs-list').querySelector(`[data-job="${job.id}"] .job-progress`);if(node)showProgress(node,job);}return;}jobSnapshot=signature;
  const logs=new Map([...$('jobs-list').querySelectorAll('[data-job]')].map(node=>[node.dataset.job,node.querySelector('pre')]));
  $('jobs-list').replaceChildren();ui($('jobs-count'),()=>t(String(jobs.length)));
  for(const job of jobs.slice(0,20)){
   const article=document.createElement('article');article.className='job';article.dataset.job=job.id;
   const row=document.createElement('div');row.className='job-head';const label=document.createElement('strong');ui(label,()=>`#${job.id} · ${{ace:'ACE',sky:'SkyTNT',both:'ACE + SkyTNT',heritage:'Dizzy DNA'}[job.model]||job.model} · ${t(job.message)}`);row.append(label);
   const action=(text,handler)=>{const button=document.createElement('button');button.type='button';ui(button,()=>t(text));button.addEventListener('click',handler);row.append(button);};
   if(['queued','running'].includes(job.status))action('Остановить',async()=>{try{await api(`/api/jobs/${job.id}/cancel`,'POST',{});await pollJobs();}catch(e){message('generation-status',e.message,true);}});
   if(['failed','partial','interrupted','cancelled'].includes(job.status))action('Продолжить',async()=>{try{await api(`/api/jobs/${job.id}/retry`,'POST',{});await pollJobs();}catch(e){message('generation-status',e.message,true);}});
   if(job.tracks?.length)action('Открыть результаты',async()=>{try{await settle();location.href='/#'+job.tracks[0];location.reload();}catch(e){message('generation-status',e.message,true);}});
   action('Журнал',async()=>{const old=article.querySelector('pre');if(old){old.remove();return;}try{const result=await api(`/api/jobs/${job.id}/log`);const pre=document.createElement('pre');if(result.text)pre.textContent=result.text;else ui(pre,'Журнал пока пуст');article.append(pre);}catch(e){message('generation-status',e.message,true);}});
   article.append(row);const progress=document.createElement('div');progress.className='job-progress';showProgress(progress,job);article.append(progress);
   if(logs.get(job.id))article.append(logs.get(job.id));
   if(job.error){const text=document.createElement('p');text.className='status-line error';ui(text,()=>t(job.error));article.append(text);}$('jobs-list').append(article);
  }
 }catch(error){message('generation-status','Связь с сервером: '+error.message,true);}
}
function backupDescription(id,value){try{localStorage.setItem('ai4ay:description:'+id,JSON.stringify(value));}catch{}}
async function flushDescriptions(){
 if(descriptionSaving)return;descriptionSaving=true;
 try{for(const id of [...dirtyDescriptions]){
  if(descriptionErrors.has(id))continue;
  const sent={...descriptionCache.get(id)};
  try{const saved=await api('/api/descriptions/'+id,'PUT',sent),current=descriptionCache.get(id);current.revision=saved.revision;current.updatedAt=saved.updatedAt;if(current.description===sent.description){dirtyDescriptions.delete(id);try{localStorage.removeItem('ai4ay:description:'+id);}catch{}}else backupDescription(id,current);}
  catch(error){descriptionErrors.set(id,error.message);}
 }}finally{descriptionSaving=false;descriptionStatus();}
 if([...dirtyDescriptions].some(id=>!descriptionErrors.has(id)))descriptionTimer=setTimeout(flushDescriptions,300);
}
function descriptionStatus(){if(!selectedTrack)return;const id=selectedTrack.id;message('description-status',descriptionErrors.get(id)||(dirtyDescriptions.has(id)?'Сохраняем описание…':'Описание сохранено'),descriptionErrors.has(id));}
async function selectTrack(track){
 selectedTrack=track;saveSelection();$('description-edit').disabled=true;$('description-edit').value='';message('description-status','Загружаем описание…');
 $('qc-details').hidden=!track.reviewQC;ui($('qc-info'),()=>t(JSON.stringify(track.reviewQC||{},null,2)));
 try{
  if(!descriptionCache.has(track.id)){
   const remote=await api('/api/descriptions/'+track.id);let pending=null;try{pending=JSON.parse(localStorage.getItem('ai4ay:description:'+track.id)||'null');}catch{}
   if(pending&&pending.description!==remote.description){descriptionCache.set(track.id,pending);dirtyDescriptions.add(track.id);if(pending.revision!==remote.revision)descriptionErrors.set(track.id,'Описание изменилось в другой вкладке. Ваш текст оставлен локально.');else flushDescriptions();}else descriptionCache.set(track.id,remote);
  }
  if(selectedTrack.id!==track.id)return;
  $('description-edit').value=descriptionCache.get(track.id).description;ui($('description-edit'),()=>track.brief||t('Ваше описание'),{},'placeholder');$('description-edit').disabled=false;descriptionStatus();
 }catch(error){message('description-status',error.message,true);}
}
window.addEventListener('ai4ay:select',event=>selectTrack(event.detail));
$('description-edit').addEventListener('input',()=>{if(!selectedTrack)return;const id=selectedTrack.id,value=descriptionCache.get(id);value.description=$('description-edit').value;dirtyDescriptions.add(id);backupDescription(id,value);clearTimeout(descriptionTimer);descriptionTimer=setTimeout(flushDescriptions,500);descriptionStatus();});
$('description-retry').addEventListener('click',async()=>{if(!selectedTrack)return;try{const id=selectedTrack.id,remote=await api('/api/descriptions/'+id);descriptionCache.get(id).revision=remote.revision;descriptionErrors.delete(id);await flushDescriptions();}catch(e){message('description-status',e.message,true);}});
async function settle(){await window.ai4ay.settle();const until=Date.now()+15000;while(dirtyDescriptions.size){if(descriptionErrors.size)throw Error('Сначала сохраните описание: '+[...descriptionErrors.values()][0]);await flushDescriptions();if(Date.now()>until)throw Error('Описание ещё не сохранено. Повторите экспорт.');await new Promise(r=>setTimeout(r,100));}}
function download(value){const a=document.createElement('a');a.href=value.url;a.download=value.filename;document.body.append(a);a.click();a.remove();}
async function exportArchive(ids,button){button.disabled=true;message('export-status','Собираем архив: аудио, MP3, ноты, метаданные и промежуточные файлы…');try{await settle();download(await api('/api/exports','POST',{ids}));message('export-status','Архив готов. Копия также сохранена в data/exports.');}catch(error){message('export-status',error.message,true);}finally{button.disabled=false;saveSelection();}}
$('export-track').addEventListener('click',()=>selectedTrack&&exportArchive([selectedTrack.id],$('export-track')));
$('export-selected').addEventListener('click',()=>exportArchive([...exportSelection],$('export-selected')));
$('include-export').addEventListener('change',()=>{if(!selectedTrack)return;$('include-export').checked?exportSelection.add(selectedTrack.id):exportSelection.delete(selectedTrack.id);saveSelection();});
$('select-good').addEventListener('click',()=>{for(const [id,r] of Object.entries(window.ai4ay.reviews))if(r.decision==='keep'||r.rating>=4&&r.decision!=='reject')exportSelection.add(id);saveSelection();});
$('clear-selection').addEventListener('click',()=>{exportSelection.clear();saveSelection();});
$('export-mp3').addEventListener('click',async()=>{if(!selectedTrack)return;const button=$('export-mp3');button.disabled=true;message('export-status','Сохраняем MP3 текущего звучания…');try{await settle();download(await api('/api/mp3','POST',{id:selectedTrack.id,mode:$('renderer').value}));message('export-status','MP3 сохранён с названием и описанием.');}catch(e){message('export-status',e.message,true);}finally{button.disabled=false;}});
$('export-vt2')?.addEventListener('click',async()=>{if(!selectedTrack)return;const button=$('export-vt2');button.disabled=true;message('export-status','Готовим модуль Vortex Tracker II (.vt2)…');try{await settle();download(await api('/api/vt2','POST',{id:selectedTrack.id}));message('export-status','Модуль .vt2 сохранён.');}catch(e){message('export-status',e.message,true);}finally{button.disabled=false;}});
$('export-z80')?.addEventListener('click',async()=>{if(!selectedTrack)return;const button=$('export-z80');button.disabled=true;message('export-status','Собираем пакет Z80 (.ayz, плеер .asm, метки сцен)…');try{await settle();download(await api('/api/z80','POST',{id:selectedTrack.id}));message('export-status','Пакет Z80 сохранён.');}catch(e){message('export-status',e.message,true);}finally{button.disabled=false;}});
window.addEventListener('beforeunload',event=>{if(dirtyDescriptions.size){event.preventDefault();event.returnValue='';}});
async function start(){
 try{
  const settings=await api('/api/settings');templateOptions(await api('/api/templates'));
  for(const [pc,note] of ['C','C♯','D','E♭','E','F','F♯','G','A♭','A','B♭','B'].entries())for(const [mode,label] of [['major','мажор'],['minor','минор']]){const option=document.createElement('option');option.value=pc+':'+mode;ui(option,()=>note+' · '+t(label));$('gen-key').append(option);}
  try{const saved=JSON.parse(localStorage.getItem('ai4ay:last-generation')||'null');if(saved){for(const [field,id] of Object.entries({model:'model',preset:'preset',count:'count',duration:'duration',bpm:'bpm',seed:'seed',key:'key',meter:'meter',instrumentProfile:'profile',seedArchetype:'archetype',frameRate:'framerate',stereoMode:'stereo',title:'title',description:'description'}))if(saved[field]!=null&&$('gen-'+id)){$('gen-'+id).value=saved[field];if(field==='title')$('gen-title').dataset.i18nDirty='true';}if(!$('gen-preset').value)$('gen-preset').value='custom';syncForm();if(saved.prompt)$('gen-prompt').value=saved.prompt;$('gen-qc').checked=saved.autoQC!==false;}else syncForm();}catch{syncForm();}
  saveSelection();if(window.ai4ay.current)selectTrack(window.ai4ay.current);await pollJobs();
 }catch(e){message('generation-status',e.message,true);}
 setInterval(pollJobs,2500);
}
start();
