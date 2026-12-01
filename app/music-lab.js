const $=id=>document.getElementById(id),audio=$('audio');
const decisions={keep:'Оставить',revise:'Доработать',reject:'Отвергнуть'};
let manifest,current,reviews={},serverReviews={},pending=new Set(),conflicts=new Set(),saveErrors=new Map(),saving=false,timer,backupKey,changeToken=0,loadedRenderer='ayumi',rendererPreference=null;
const empty=()=>({decision:'',rating:0,comment:'',revision:0});
const clone=value=>JSON.parse(JSON.stringify(value));
const same=(a,b)=>['decision','rating','comment'].every(k=>a?.[k]===b?.[k]);
const time=seconds=>`${Math.floor(Math.max(0,seconds)/60)}:${String(Math.floor(Math.max(0,seconds)%60)).padStart(2,'0')}`;
const tempo=value=>Number(value.toFixed(1)).toLocaleString('ru');
const duration=()=>Number.isFinite(audio.duration)?audio.duration:(current?.duration||0);
const matches=(track,source)=>{if(source==='all')return true;if(source==='skytnt')return track.source!=='ace-step';if(source.startsWith('round-')){const [r,model]=source.slice(6).split('/');return track.round===r&&(!model||track.source===model);}return track.source===source;};
function visible(track,source){
 const search=($('library-search')?.value||'').trim().toLocaleLowerCase(),model=$('library-model')?.value||'all',review=$('library-review')?.value||'all',r=reviews[track.id]||empty();
 if(!matches(track,source))return false;
 if(model==='ace'&&track.source!=='ace-step'||model==='sky'&&track.source==='ace-step')return false;
 if(search&&![track.title,track.brief,track.promptCaption].join(' ').toLocaleLowerCase().includes(search))return false;
 return review==='all'||review==='unreviewed'&&!(r.rating||r.decision||r.comment.trim())||review==='good'&&(r.decision==='keep'||r.rating>=4&&r.decision!=='reject')||r.decision===review;
}
function filter(source=document.querySelector('.catalog-filter [aria-pressed=true]')?.dataset.source||'all'){
 if(!manifest)return;
 for(const b of document.querySelectorAll('.catalog-filter button'))b.setAttribute('aria-pressed',String(b.dataset.source===source));
 let count=0;
 for(const family of document.querySelectorAll('.family')){
  for(const button of family.querySelectorAll('[data-track]')){button.hidden=!visible(manifest.tracks.find(t=>t.id===button.dataset.track),source);if(!button.hidden)count++;}
  family.hidden=![...family.querySelectorAll('[data-track]')].some(b=>!b.hidden);
 }
 $('visible-count').textContent=`Показано ${count} / ${manifest.tracks.length}`;
}
function showError(message){$('error').textContent=message;$('error').hidden=!message;}
function currentReview(){return reviews[current.id]||=empty();}
function backup(){try{localStorage.setItem(backupKey,JSON.stringify({batch:manifest.batch,tracks:reviews,pending:[...pending]}));}catch{showError('Не удалось записать резервную копию в браузер. Отзывы сохраняются на сервер; перед закрытием можно скачать JSON.');}}
function status(){
 if(!current)return;
 const id=current.id,r=currentReview();
 $('save-status').textContent=conflicts.has(id)?'Конфликт с другой вкладкой. Ваш текст сохранён локально.':saveErrors.has(id)?'Не удалось сохранить: '+saveErrors.get(id):pending.has(id)?'Сохраняем отзыв…':r.revision?'Сохранено на этом компьютере':'Отзыв сохранится автоматически';
 $('retry').hidden=!(saveErrors.has(id)||conflicts.has(id));
 $('retry').textContent=conflicts.has(id)?'Сохранить мою версию поверх':'Повторить сохранение';
}
async function flush(){
 if(saving||!pending.size)return;
 saving=true;
 const attempted=[...pending];
 for(const id of attempted){
  if(conflicts.has(id))continue;
  const sent=clone(reviews[id]);
  try{
   const response=await fetch('/api/feedback/'+id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({...sent,batch:manifest.batch}),keepalive:true});
   const result=await response.json();
   if(!response.ok){if(response.status===409)conflicts.add(id);throw Error(result.error||response.statusText);}
   serverReviews[id]=result;reviews[id].revision=result.revision;reviews[id].updatedAt=result.updatedAt;saveErrors.delete(id);
   if(same(sent,reviews[id]))pending.delete(id);
  }catch(error){saveErrors.set(id,error.message);}
 }
 saving=false;backup();status();
 if([...pending].some(id=>!saveErrors.has(id)&&!conflicts.has(id)))timer=setTimeout(flush,150);
}
function changed(){
 pending.add(current.id);saveErrors.delete(current.id);backup();updateMarks();status();clearTimeout(timer);timer=setTimeout(flush,500);
}
function updateMarks(){
 let count=0;
 for(const track of manifest.tracks){
  const r=reviews[track.id]||empty(),reviewed=!!(r.decision||r.rating||r.comment.trim());if(reviewed)count++;
  const button=document.querySelector(`[data-track="${track.id}"]`);
  button.querySelector('.review-mark').textContent=[decisions[r.decision],r.rating?`${r.rating}/5`:'',r.comment.trim()?'комментарий':''].filter(Boolean).join(' · ')||'Без отзыва';
 }
 $('review-count').textContent=`Оценено ${count} / ${manifest.tracks.length}`;
 filter();
}
function renderCatalog(){
 const groups=Map.groupBy(manifest.tracks,t=>t.family);let number=0;
 for(const tracks of groups.values()){
  const section=document.createElement('article');section.className='family';section.dataset.source=tracks[0].source;
  const heading=document.createElement('div');heading.className='family-head';
  const index=document.createElement('span');index.className='number';index.textContent=String(++number).padStart(2,'0');
  const title=document.createElement('h3');title.textContent=tracks[0].title;heading.append(index,title);
  const brief=document.createElement('p');brief.textContent=tracks[0].brief;
  const variants=document.createElement('div');variants.className='variants';
  for(const track of tracks){
   const button=document.createElement('button');button.className='variant';button.dataset.track=track.id;button.setAttribute('aria-pressed','false');button.setAttribute('aria-label',`${track.title}, вариант ${track.variant}`);
   const mark=document.createElement('span');mark.className='mark';mark.textContent='▷';
   const text=document.createElement('span'),strong=document.createElement('strong');strong.textContent=track.variantLabel||`Вариант ${track.variant}`;
   const meta=document.createElement('small');meta.textContent=`${time(track.preferredRenderer==='original'?track.originalDuration:track.duration)} · ${tempo(track.bpm)} BPM · ${track.meter}`;
   const review=document.createElement('small');review.className='review-mark';text.append(strong,meta,review);button.append(mark,text);
   button.addEventListener('click',()=>select(track.id,true));variants.append(button);
  }
  section.append(heading,brief,variants);$('catalog').append(section);
 }
}
function drawRoll(){
 if(!current)return;
 const canvas=$('roll'),width=canvas.clientWidth,height=canvas.clientHeight,scale=devicePixelRatio||1;
 canvas.width=width*scale;canvas.height=height*scale;const ctx=canvas.getContext('2d');ctx.scale(scale,scale);
 const pitches=current.notes.map(n=>n.pitch),min=Math.min(...pitches)-2,max=Math.max(...pitches)+2;
 ctx.strokeStyle='#314349';ctx.lineWidth=.5;
 for(let p=Math.ceil(min/12)*12;p<=max;p+=12){const y=height-(p-min)/(max-min)*height;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(width,y);ctx.stroke();}
 const bar=60/current.bpm*Number(current.meter.split('/')[0])*4/Number(current.meter.split('/')[1]);
 for(let s=0;s<current.duration;s+=bar){const x=s/current.duration*width;ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,height);ctx.stroke();}
 const colors=['#e9bb78','#8ed4c2','#d8a8ca'];
 for(const n of current.notes){if($('renderer').value==='lead'&&n.channel!==0)continue;ctx.fillStyle=colors[n.channel];ctx.globalAlpha=n.channel===0?.95:.65;ctx.fillRect(n.start/current.duration*width,height-(n.pitch-min)/(max-min)*height,Math.max(1,n.duration/current.duration*width),2.5);}ctx.globalAlpha=1;
}
function updateTransport(){
 if(!current)return;
 $('play').textContent=audio.paused?'▶ Слушать':'Ⅱ Пауза';
 for(const b of document.querySelectorAll('[data-track]')){const active=b.dataset.track===current.id;b.setAttribute('aria-pressed',String(active));b.querySelector('.mark').textContent=active&&!audio.paused?'Ⅱ':'▷';}
}
function updatePosition(){
 if(!current)return;
 const seconds=Number.isFinite(audio.currentTime)?audio.currentTime:0;
 $('current').textContent=time(seconds);$('seek').value=seconds;$('playhead').style.left=Math.min(100,seconds/duration()*100)+'%';
 $('seek').setAttribute('aria-valuetext',`${time(seconds)} из ${time(duration())}`);
}
function updateReview(){
 const r=currentReview();$('comment').value=r.comment;
 for(const b of $('decisions').children)b.setAttribute('aria-pressed',String(b.dataset.decision===r.decision));
 for(const b of $('ratings').children)b.setAttribute('aria-pressed',String(Number(b.dataset.rating)===r.rating));status();
}
async function play(){
 try{await audio.play();$('audio-status').textContent='';}catch(error){if(error.name!=='AbortError')$('audio-status').textContent='Не удалось включить звук. Нажмите «Слушать» ещё раз. '+error.message;}updateTransport();
}
function select(id,autoplay=false){
 const next=manifest.tracks.find(t=>t.id===id);if(!next)return;
 if(current?.id===id){if(autoplay){if(audio.paused)play();else audio.pause();}return;}
 const token=++changeToken;audio.pause();current=next;
 const desired=rendererPreference||current.preferredRenderer||'ayumi';
 $('renderer').value=current.files[desired]?desired:(current.preferredRenderer||'ayumi');
 $('renderer').querySelector('[value=original]').disabled=!current.files.original;
 $('renderer').querySelector('[value=lead]').disabled=!current.files.lead;
 if(['original','lead'].includes($('renderer').value)&&!current.files[$('renderer').value])$('renderer').value='ayumi';
 loadedRenderer=$('renderer').value;
 audio.src='/media/'+(current.files[$('renderer').value]||current.files.audio);audio.load();audio.loop=$('loop').checked;
 history.replaceState(null,'','#'+id);$('listen').hidden=false;
 const variant=current.variantLabel||current.variant;
 $('track-title').textContent=current.title.endsWith(' · '+variant)?current.title:`${current.title} · ${variant}`;
 $('track-meta').textContent=`${current.tags.join(' / ')} · ${tempo(current.bpm)} BPM · ${current.meter}`;
 $('source-note').textContent=current.round==='02'?'Новая партия после разметки. Автоотбор проверяет дефекты; музыкальное качество ещё нужно оценить.':'';
 if(current.round==='03')$('source-note').textContent='Новая проба: простые мелодии по Seeds. По умолчанию — исходное аудио ACE. A: описание подробнее; B: короткий запрос.';
 if(Number(current.round)>=4)$('source-note').textContent='Полная аранжировка с ровным пульсом, без принудительной концовки. Автоотбор проверяет дефекты; музыкальное качество нужно оценить на слух.';
 if(current.adaptationStatus==='flagged-draft')$('source-note').textContent+=current.arrangementKind==='melody-only'?' В AY-переносе есть сомнительные ноты: сопровождение не добавлено.':' Черновой перенос содержит сомнительные места: их нужно проверить на слух.';
 if(current.transcription)$('source-note').textContent+=` Для AY взят фрагмент исходной записи с ${current.transcription.sourceWindowStart.toFixed(2)} с; распознавание нот может ошибаться.`;
 $('prompt-details').hidden=!current.promptCaption;
 $('prompt-caption').textContent=current.promptCaption||'';
 $('prompt-source').textContent=current.seedPromptFile?`По описанию Music/Seeds/${current.seedPromptFile}. Исходный MIDI в генерацию ACE не подавался.`:'';
 $('duration').textContent=time(current.duration);$('seek').max=current.duration;$('seek').value=0;$('audio-status').textContent='';
 $('downloads').replaceChildren();
 for(const [key,label] of [['ayumi','WAV: Ayumi'],['lead','WAV: только мелодия'],['audio','WAV: игровой YM'],['original','Исходное аудио ACE'],['ym','AY / YM'],['midi','MIDI: 3 канала'],['raw',current.source==='ace-step'?'MIDI: распознанная мелодия':'MIDI модели'],['primer','MIDI-зачин'],['seed','Исходный Music/Seeds']]){
  if(!current.files[key])continue;
  const a=document.createElement('a');a.textContent=label;a.href='/media/'+current.files[key];a.download=current.files[key];$('downloads').append(a);
 }
 $('parameters').textContent=`${current.stats.sourceNotes} нот в аранжировке · ${current.stats.clock.toLocaleString('ru')} Гц · регистры ${current.stats.registerRate} Гц · seed ${current.seed}`;
 $('track-method').textContent=current.source==='ace-step'?'ACE-Step сгенерировала аудио. Ведущая мелодия извлечена в MIDI; ритм выровнен, сопровождение и каденция добавлены отдельно. Исходное аудио доступно в переключателе звучания.':current.round==='02'?'SkyTNT сгенерировала ведущий голос. Отобраны варианты без длинных провалов и чрезмерных повторов; ритм, сопровождение и каденция обработаны отдельно. Исходный MIDI сохранён.':'Продолжение модели сведено в три канала. Исходный MIDI содержит также короткий зачин. Зацикливание этой первой подборки черновое.';
 if(current.round==='03')$('track-method').textContent='ACE получила только музыкальное описание. A и B используют одинаковый seed; отличается подробность запроса. Ноты для AY распознаны отдельно и выровнены по сетке. Первая нота не заменялась, новая концовка не сочинялась. '+(current.arrangementKind==='melody-only'?'Из-за расхождения с заданным ладом сохранена только извлечённая мелодия, без добавленного сопровождения.':'Бас и тихие ответы добавлены отдельно; можно отключить их в режиме «Только мелодия».')+' Эти фрагменты пока не являются готовыми игровыми циклами.';
 if(Number(current.round)>=4)$('track-method').textContent=current.source==='ace-step'?'ACE получила музыкальное описание. Ноты распознаны отдельно; бас и тихие ответы для AY добавлены после распознавания. Первые и последние ноты не подменялись. Исходная запись доступна для сравнения.':'SkyTNT продолжила нотный зачин. Применён отбор по паузам, повторам и скачкам; сопровождение добавлено отдельно. Ритм ограничен ровными восьмыми и четвертями. Принудительной новой концовки нет.';
 updateReview();updateTransport();updatePosition();drawRoll();
 window.dispatchEvent(new CustomEvent('musiclab:select',{detail:current}));
 if(autoplay&&token===changeToken)play();
}
async function start(){
 try{
  const [m,f]=await Promise.all([fetch('/media/manifest.json'),fetch('/api/feedback')]);if(!m.ok||!f.ok)throw Error('Сервер не отдал подборку или отзывы.');
  manifest=await m.json();const state=await f.json();if(state.batch!==manifest.batch)throw Error('Подборка и отзывы имеют разные версии.');
  serverReviews=state.tracks;reviews=clone(serverReviews);backupKey='looking-glass:music-review:'+manifest.batch;
  try{
   const local=JSON.parse(localStorage.getItem(backupKey)||'null');
   if(local?.batch===manifest.batch)for(const id of local.pending||[]){
    if(!manifest.tracks.some(t=>t.id===id)||!local.tracks[id])continue;
    const r=local.tracks[id],remote=serverReviews[id]||empty();if(same(r,remote))continue;
    reviews[id]=r;pending.add(id);if(r.revision!==remote.revision)conflicts.add(id);
   }
  }catch{/* Disk copy remains authoritative when the optional browser backup is unavailable. */}
  if(manifest.defaultSource){const latest=document.createElement('button');latest.dataset.source=manifest.defaultSource;latest.textContent='Последняя партия';latest.setAttribute('aria-pressed','false');document.querySelector('.catalog-filter').prepend(latest);}
  renderCatalog();updateMarks();$('summary').textContent=manifest.tracks.length?`${manifest.tracks.length} вариантов · исходное аудио и перенос в AY`:'Библиотека пуста. Создайте первую партию.';
  for(const button of document.querySelectorAll('.catalog-filter [data-source^="round-"]'))button.hidden=!manifest.tracks.some(t=>matches(t,button.dataset.source));
  document.querySelector('[data-source="ace-step"]').hidden=!manifest.tracks.some(t=>t.source==='ace-step');
  if(manifest.defaultSource&&!location.hash)filter(manifest.defaultSource);
  $('export').disabled=false;
  if(manifest.tracks.length){select(location.hash.slice(1)||manifest.tracks[0].id);if(!current)select(manifest.tracks[0].id);}else $('generator-panel').open=true;
  if(pending.size)flush();
 }catch(error){showError('Не удалось загрузить музыкальную подборку: '+error.message);$('summary').textContent='Подборка недоступна';}
}
$('play').addEventListener('click',()=>audio.paused?play():audio.pause());
for(const [id,direction] of [['prev',-1],['next',1]])$(id).addEventListener('click',()=>{
 const source=document.querySelector('.catalog-filter [aria-pressed=true]')?.dataset.source||'all';
 const tracks=manifest.tracks.filter(t=>visible(t,source)),index=tracks.indexOf(current);if(!tracks.length)return;
 select(tracks[(index+direction+tracks.length)%tracks.length].id,!audio.paused);
});
$('loop').addEventListener('change',()=>audio.loop=$('loop').checked);
$('renderer').addEventListener('change',()=>{
 if(!current)return;
 const wasPlaying=!audio.paused,token=++changeToken,newRenderer=$('renderer').value,offset=current.transcription?.sourceWindowStart||0;
 rendererPreference=newRenderer;
 const position=audio.currentTime-(loadedRenderer==='original'?offset:0)+(newRenderer==='original'?offset:0);
 loadedRenderer=newRenderer;
 audio.pause();audio.src='/media/'+(current.files[$('renderer').value]||current.files.audio);audio.load();
 drawRoll();
 audio.addEventListener('loadedmetadata',()=>{if(token!==changeToken)return;audio.currentTime=Math.max(0,Math.min(position,duration()-.01));if(wasPlaying)play();},{once:true});
});
document.querySelector('.catalog-filter').addEventListener('click',event=>{
 const source=event.target.dataset.source;if(!source)return;
 filter(source);
});
audio.volume=.5;
$('volume').addEventListener('input',()=>{audio.volume=Number($('volume').value)/100;$('volume-value').textContent=$('volume').value+'%';});
$('seek').addEventListener('input',()=>{audio.currentTime=Number($('seek').value);updatePosition();});
$('roll').addEventListener('click',event=>{const box=$('roll').getBoundingClientRect();audio.currentTime=(event.clientX-box.left)/box.width*duration();updatePosition();});
audio.addEventListener('loadedmetadata',()=>{$('seek').max=duration();$('duration').textContent=time(duration());$('roll').style.opacity=$('renderer').value==='original'?'0.15':'1';$('roll').setAttribute('aria-label',$('renderer').value==='original'?'Исходное аудио ACE: нотная разметка относится к AY-аранжировке':'Ноты трёх каналов');updatePosition();});
audio.addEventListener('timeupdate',updatePosition);for(const type of ['play','pause','ended'])audio.addEventListener(type,updateTransport);
audio.addEventListener('waiting',()=>{$('audio-status').textContent='Загружаем звук…';});audio.addEventListener('playing',()=>{$('audio-status').textContent='';});
audio.addEventListener('error',()=>{$('audio-status').textContent='Не удалось загрузить запись. Проверьте, что сервер запущен.';});
$('decisions').addEventListener('click',event=>{const value=event.target.dataset.decision;if(!value)return;const r=currentReview();r.decision=r.decision===value?'':value;updateReview();changed();});
$('ratings').addEventListener('click',event=>{const value=Number(event.target.dataset.rating);if(!value)return;const r=currentReview();r.rating=r.rating===value?0:value;updateReview();changed();});
$('comment').addEventListener('input',()=>{currentReview().comment=$('comment').value;changed();});
$('timestamp').addEventListener('click',()=>{const field=$('comment'),mode=$('renderer').value;field.setRangeText(`[${mode==='original'?'ACE ':mode==='lead'?'Мелодия ':''}${time(audio.currentTime)}] `,field.selectionStart,field.selectionEnd,'end');currentReview().comment=field.value;changed();field.focus();});
$('retry').addEventListener('click',async()=>{
 const id=current.id;
 if(conflicts.has(id)){
  try{const response=await fetch('/api/feedback');if(!response.ok)throw Error(response.statusText);const state=await response.json();reviews[id].revision=state.tracks[id]?.revision||0;conflicts.delete(id);}catch(error){saveErrors.set(id,error.message);status();return;}
 }
 saveErrors.delete(id);flush();
});
$('export').addEventListener('click',()=>{
 const data={format:'looking-glass-music-feedback',version:1,batch:manifest.batch,exportedAt:new Date().toISOString(),tracks:reviews};
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));a.download=`looking-glass-music-review-${new Date().toISOString().slice(0,10)}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
});
$('copy-link').addEventListener('click',async()=>{try{await navigator.clipboard.writeText(location.href);$('copy-link').textContent='Ссылка скопирована';setTimeout(()=>$('copy-link').textContent='Ссылка на вариант',1500);}catch{showError('Скопируйте адрес страницы из адресной строки: '+location.href);}});
document.addEventListener('keydown',event=>{if(event.code==='Space'&&!event.repeat&&!['INPUT','TEXTAREA','BUTTON','SUMMARY','A','SELECT'].includes(event.target.tagName)&&!event.target.isContentEditable&&current){event.preventDefault();audio.paused?play():audio.pause();}});
window.addEventListener('hashchange',()=>{if(manifest)select(location.hash.slice(1));});
window.addEventListener('resize',drawRoll);
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden')flush();});
window.addEventListener('online',()=>{saveErrors.clear();flush();});
window.addEventListener('beforeunload',event=>{if(pending.size){backup();flush();event.preventDefault();event.returnValue='';}});
window.musicLab={get current(){return current;},get reviews(){return reviews;},get manifest(){return manifest;},filter:()=>filter(),async settle(){const until=Date.now()+15000;while(pending.size){if(conflicts.size||saveErrors.size)throw Error('Сначала сохраните отзыв или разрешите конфликт вкладок.');await flush();if(Date.now()>until)throw Error('Отзыв ещё не сохранён. Повторите экспорт.');await new Promise(r=>setTimeout(r,100));}}};
start();
