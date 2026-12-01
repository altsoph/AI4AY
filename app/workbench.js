const $=id=>document.getElementById(id);
const api=async(path,method='GET',body)=>{const response=await fetch(path,{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});const value=await response.json();if(!response.ok)throw Error(value.error||response.statusText);return value;};
const message=(id,text,error=false)=>{$(id).textContent=text;$(id).classList.toggle('error',error);};
let presets=[],selectedTrack=null,jobSnapshot='',descriptionSaving=false,descriptionTimer;
const descriptionCache=new Map(),dirtyDescriptions=new Set(),descriptionErrors=new Map();
let exportSelection=new Set();try{exportSelection=new Set(JSON.parse(localStorage.getItem('musiclab:export-selection')||'[]'));}catch{}
function saveSelection(){try{localStorage.setItem('musiclab:export-selection',JSON.stringify([...exportSelection]));}catch{}$('export-count').textContent=String(exportSelection.size);$('export-selected').disabled=!exportSelection.size;if(selectedTrack)$('include-export').checked=exportSelection.has(selectedTrack.id);}
function syncForm(){
 const model=$('gen-model').value,custom=$('gen-preset').value==='custom',all=$('gen-preset').value==='all';
 $('gen-prompt-wrap').hidden=all||model==='sky';$('gen-title-wrap').hidden=!custom;$('gen-duration').disabled=model==='sky';
 $('gen-midi-wrap').hidden=model==='ace'||all;
 $('gen-explanation').textContent=model==='sky'?'SkyTNT получает нотный зачин выбранной темы. Текстовое описание не является входом этой модели.':'ACE получает музыкальное описание. Исходная запись и адаптация в AY сохраняются отдельно.';
 const preset=presets.find(p=>p.theme===$('gen-preset').value);
 if(preset)$('gen-prompt').value=preset.captions[0];
}
function form(){return {model:$('gen-model').value,preset:$('gen-preset').value,count:Number($('gen-count').value),duration:Number($('gen-duration').value),bpm:$('gen-bpm').value?Number($('gen-bpm').value):null,key:$('gen-key').value,meter:$('gen-meter').value,seed:$('gen-seed').value?Number($('gen-seed').value):null,prompt:$('gen-prompt-wrap').hidden?'':$('gen-prompt').value,title:$('gen-title').value,autoQC:$('gen-qc').checked};}
$('generator-form').addEventListener('submit',async e=>{e.preventDefault();$('generate').disabled=true;try{const request=form();try{localStorage.setItem('musiclab:last-generation',JSON.stringify(request));}catch{}const file=$('gen-midi-wrap').hidden?null:$('gen-midi').files[0];if(file){if(file.size>65536)throw Error('MIDI должен быть не больше 64 КБ.');const bytes=new Uint8Array(await file.arrayBuffer());request.primerBase64=btoa(String.fromCharCode(...bytes));request.primerName=file.name;}const job=await api('/api/jobs','POST',request);message('generation-status',`Задание ${job.id} добавлено в очередь: ${job.requested} вариантов.`);$('jobs-panel').open=true;await pollJobs();}catch(error){message('generation-status',error.message,true);}finally{$('generate').disabled=false;}});
for(const id of ['gen-model','gen-preset'])$(id).addEventListener('change',()=>{if($('gen-model').value!=='ace'&&$('gen-preset').value==='custom')$('gen-model').value='ace';syncForm();});
async function pollJobs(){
 try{
  const jobs=await api('/api/jobs'),signature=JSON.stringify(jobs);
  if(signature===jobSnapshot)return;jobSnapshot=signature;
  $('jobs-list').replaceChildren();$('jobs-count').textContent=String(jobs.length);
  for(const job of jobs.slice(0,20)){
   const article=document.createElement('article');article.className='job';article.dataset.job=job.id;
   const row=document.createElement('div');row.className='job-head';const label=document.createElement('strong');label.textContent=`#${job.id} · ${job.model} · ${job.message}`;row.append(label);
   const action=(text,handler)=>{const button=document.createElement('button');button.type='button';button.textContent=text;button.addEventListener('click',handler);row.append(button);};
   if(['queued','running'].includes(job.status))action('Остановить',async()=>{try{await api(`/api/jobs/${job.id}/cancel`,'POST',{});await pollJobs();}catch(e){message('generation-status',e.message,true);}});
   if(['failed','partial','interrupted','cancelled'].includes(job.status))action('Продолжить',async()=>{try{await api(`/api/jobs/${job.id}/retry`,'POST',{});await pollJobs();}catch(e){message('generation-status',e.message,true);}});
   if(job.tracks?.length)action('Открыть результаты',async()=>{try{await settle();location.href='/#'+job.tracks[0];location.reload();}catch(e){message('generation-status',e.message,true);}});
   action('Журнал',async()=>{const old=article.querySelector('pre');if(old){old.remove();return;}try{const result=await api(`/api/jobs/${job.id}/log`);const pre=document.createElement('pre');pre.textContent=result.text||'Журнал пока пуст';article.append(pre);}catch(e){message('generation-status',e.message,true);}});
   article.append(row);if(job.error){const text=document.createElement('p');text.className='status-line error';text.textContent=job.error;article.append(text);}$('jobs-list').append(article);
  }
 }catch(error){message('generation-status','Связь с сервером: '+error.message,true);}
}
function backupDescription(id,value){try{localStorage.setItem('musiclab:description:'+id,JSON.stringify(value));}catch{}}
async function flushDescriptions(){
 if(descriptionSaving)return;descriptionSaving=true;
 try{for(const id of [...dirtyDescriptions]){
  if(descriptionErrors.has(id))continue;
  const sent={...descriptionCache.get(id)};
  try{const saved=await api('/api/descriptions/'+id,'PUT',sent),current=descriptionCache.get(id);current.revision=saved.revision;current.updatedAt=saved.updatedAt;if(current.description===sent.description){dirtyDescriptions.delete(id);try{localStorage.removeItem('musiclab:description:'+id);}catch{}}else backupDescription(id,current);}
  catch(error){descriptionErrors.set(id,error.message);}
 }}finally{descriptionSaving=false;descriptionStatus();}
 if([...dirtyDescriptions].some(id=>!descriptionErrors.has(id)))descriptionTimer=setTimeout(flushDescriptions,300);
}
function descriptionStatus(){if(!selectedTrack)return;const id=selectedTrack.id;message('description-status',descriptionErrors.get(id)||(dirtyDescriptions.has(id)?'Сохраняем описание…':'Описание сохранено'),descriptionErrors.has(id));}
async function selectTrack(track){
 selectedTrack=track;saveSelection();$('description-edit').disabled=true;$('description-edit').value='';message('description-status','Загружаем описание…');
 $('qc-details').hidden=!track.reviewQC;$('qc-info').textContent=JSON.stringify(track.reviewQC||{},null,2);
 try{
  if(!descriptionCache.has(track.id)){
   const remote=await api('/api/descriptions/'+track.id);let pending=null;try{pending=JSON.parse(localStorage.getItem('musiclab:description:'+track.id)||'null');}catch{}
   if(pending&&pending.description!==remote.description){descriptionCache.set(track.id,pending);dirtyDescriptions.add(track.id);if(pending.revision!==remote.revision)descriptionErrors.set(track.id,'Описание изменилось в другой вкладке. Ваш текст оставлен локально.');else flushDescriptions();}else descriptionCache.set(track.id,remote);
  }
  if(selectedTrack.id!==track.id)return;
  $('description-edit').value=descriptionCache.get(track.id).description;$('description-edit').placeholder=track.brief||'Ваше описание';$('description-edit').disabled=false;descriptionStatus();
 }catch(error){message('description-status',error.message,true);}
}
window.addEventListener('musiclab:select',event=>selectTrack(event.detail));
$('description-edit').addEventListener('input',()=>{if(!selectedTrack)return;const id=selectedTrack.id,value=descriptionCache.get(id);value.description=$('description-edit').value;dirtyDescriptions.add(id);backupDescription(id,value);clearTimeout(descriptionTimer);descriptionTimer=setTimeout(flushDescriptions,500);descriptionStatus();});
$('description-retry').addEventListener('click',async()=>{if(!selectedTrack)return;try{const id=selectedTrack.id,remote=await api('/api/descriptions/'+id);descriptionCache.get(id).revision=remote.revision;descriptionErrors.delete(id);await flushDescriptions();}catch(e){message('description-status',e.message,true);}});
async function settle(){await window.musicLab.settle();const until=Date.now()+15000;while(dirtyDescriptions.size){if(descriptionErrors.size)throw Error('Сначала сохраните описание: '+[...descriptionErrors.values()][0]);await flushDescriptions();if(Date.now()>until)throw Error('Описание ещё не сохранено. Повторите экспорт.');await new Promise(r=>setTimeout(r,100));}}
function download(value){const a=document.createElement('a');a.href=value.url;a.download=value.filename;document.body.append(a);a.click();a.remove();}
async function exportArchive(ids,button){button.disabled=true;message('export-status','Собираем архив: аудио, MP3, ноты, метаданные и промежуточные файлы…');try{await settle();download(await api('/api/exports','POST',{ids}));message('export-status','Архив готов. Копия также сохранена в data/exports.');}catch(error){message('export-status',error.message,true);}finally{button.disabled=false;saveSelection();}}
$('export-track').addEventListener('click',()=>selectedTrack&&exportArchive([selectedTrack.id],$('export-track')));
$('export-selected').addEventListener('click',()=>exportArchive([...exportSelection],$('export-selected')));
$('include-export').addEventListener('change',()=>{if(!selectedTrack)return;$('include-export').checked?exportSelection.add(selectedTrack.id):exportSelection.delete(selectedTrack.id);saveSelection();});
$('select-good').addEventListener('click',()=>{for(const [id,r] of Object.entries(window.musicLab.reviews))if(r.decision==='keep'||r.rating>=4&&r.decision!=='reject')exportSelection.add(id);saveSelection();});
$('clear-selection').addEventListener('click',()=>{exportSelection.clear();saveSelection();});
$('export-mp3').addEventListener('click',async()=>{if(!selectedTrack)return;const button=$('export-mp3');button.disabled=true;message('export-status','Сохраняем MP3 текущего звучания…');try{await settle();download(await api('/api/mp3','POST',{id:selectedTrack.id,mode:$('renderer').value}));message('export-status','MP3 сохранён с названием и описанием.');}catch(e){message('export-status',e.message,true);}finally{button.disabled=false;}});
for(const id of ['library-search','library-model','library-review'])$(id).addEventListener(id==='library-search'?'input':'change',()=>window.musicLab.filter());
window.addEventListener('beforeunload',event=>{if(dirtyDescriptions.size){event.preventDefault();event.returnValue='';}});
async function start(){
 try{
  const settings=await api('/api/settings');presets=settings.presets;
  for(const [pc,note] of ['C','C♯','D','E♭','E','F','F♯','G','A♭','A','B♭','B'].entries())for(const [mode,label] of [['major','мажор'],['minor','минор']]){const option=document.createElement('option');option.value=pc+':'+mode;option.textContent=note+' · '+label;$('gen-key').append(option);}
  for(const p of presets){const option=document.createElement('option');option.value=p.theme;option.textContent=p.title;$('gen-preset').append(option);}
  const custom=document.createElement('option');custom.value='custom';custom.textContent='Своё описание · ACE';$('gen-preset').append(custom);
  try{const saved=JSON.parse(localStorage.getItem('musiclab:last-generation')||'null');if(saved){for(const [field,id] of Object.entries({model:'model',preset:'preset',count:'count',duration:'duration',bpm:'bpm',seed:'seed',key:'key',meter:'meter',title:'title'}))if(saved[field]!=null)$('gen-'+id).value=saved[field];syncForm();if(saved.prompt)$('gen-prompt').value=saved.prompt;$('gen-qc').checked=saved.autoQC!==false;}else syncForm();}catch{syncForm();}
  saveSelection();if(window.musicLab.current)selectTrack(window.musicLab.current);await pollJobs();
 }catch(e){message('generation-status',e.message,true);}
 setInterval(pollJobs,2500);
}
start();
