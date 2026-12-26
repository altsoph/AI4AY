import {t,ui,getLanguage,setLanguage} from './i18n.js';
const $=id=>document.getElementById(id),audio=$('audio'),origRendererOption=$('renderer')?.querySelector('[value=original]');
const decisions={keep:'Оставить',revise:'Доработать',reject:'Отвергнуть'};
let manifest,current,reviews={},serverReviews={},pending=new Set(),conflicts=new Set(),saveErrors=new Map(),saving=false,timer,backupKey,changeToken=0,loadedRenderer='ayumi',rendererPreference=null;
const BLIND_ALPHA='ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
const blindHash=(s,salt='ai4ay-blind-v3:')=>{let h=2166136261;for(const ch of salt+s)h=Math.imul(h^ch.charCodeAt(0),16777619)>>>0;return h;};
const blindCode=id=>{const h=blindHash(id,'code:');return BLIND_ALPHA[h%32]+BLIND_ALPHA[(h>>>5)%32]+BLIND_ALPHA[(h>>>10)%32];};
const blindQuery=new URLSearchParams(location.search).get('blind');
let blindMode=(()=>{if(blindQuery==='1'||blindQuery==='0'){try{localStorage.setItem('ai4ay:blind',blindQuery);}catch{}return blindQuery==='1';}try{return localStorage.getItem('ai4ay:blind')==='1';}catch{return false;}})();
const resolveTrackId=raw=>{if(!raw||!manifest)return '';if(raw.startsWith('blind-')){const code=raw.slice(6);return manifest.tracks.find(t=>blindCode(t.id)===code)?.id||'';}return raw;};
const empty=()=>({decision:'',rating:0,comment:'',revision:0});
const clone=value=>JSON.parse(JSON.stringify(value));
const same=(a,b)=>['decision','rating','comment'].every(k=>a?.[k]===b?.[k]);
const time=seconds=>`${Math.floor(Math.max(0,seconds)/60)}:${String(Math.floor(Math.max(0,seconds)%60)).padStart(2,'0')}`;
const tempo=value=>Number(value.toFixed(1)).toLocaleString(getLanguage());
const duration=()=>Number.isFinite(audio.duration)?audio.duration:(current?.duration||0);
const matches=(track,source)=>{if(source==='all')return true;if(source==='skytnt')return !['ace-step','dizzy-heritage'].includes(track.source);if(source.startsWith('round-')){const [r,model]=source.slice(6).split('/');return track.round===r&&(!model||track.source===model);}return track.source===source;};
const filterFields=['library-search','library-model','library-review','library-decision','library-rating','library-comment','library-comment-text','library-sort'];
const hasReview=r=>!!(r.rating||r.decision||r.comment?.trim());
const hasComment=r=>!!r.comment?.trim();
function saveFilters(source){try{localStorage.setItem('ai4ay:filters:'+manifest.batch,JSON.stringify({source,fields:Object.fromEntries(filterFields.map(id=>[id,$(id).value]))}));}catch{}}
function restoreFilters(){
 if(blindQuery==='1'&&manifest.defaultSource){$('library-model').value='all';$('library-search').value='';return manifest.defaultSource;}
 let saved=null;try{saved=JSON.parse(localStorage.getItem('ai4ay:filters:'+manifest.batch)||'null');}catch{}
 for(const [id,value] of Object.entries(saved?.fields||{})){
  if(!filterFields.includes(id)||typeof value!=='string')continue;
  const field=$(id);if(field.tagName==='SELECT'&&![...field.options].some(o=>o.value===value))continue;
  field.value=value.slice(0,10000);
 }
 const buttons=[...document.querySelectorAll('.catalog-filter [data-source]')];
 return saved&&buttons.some(b=>b.dataset.source===saved.source)?saved.source:(!location.hash&&manifest.defaultSource||'all');
}
function visible(track,source){
 const search=($('library-search')?.value||'').trim().toLocaleLowerCase(),model=$('library-model')?.value||'all',review=$('library-review')?.value||'all',r=reviews[track.id]||empty();
 if(!matches(track,source))return false;
 if(model==='ace'&&track.source!=='ace-step'||model==='sky'&&['ace-step','dizzy-heritage'].includes(track.source)||model==='heritage'&&track.source!=='dizzy-heritage')return false;
 if(search&&![track.title,track.brief,track.promptCaption].join(' ').toLocaleLowerCase().includes(search))return false;
 if(review==='reviewed'&&!hasReview(r)||review==='unreviewed'&&hasReview(r)||review==='good'&&!(r.decision==='keep'||r.rating>=4&&r.decision!=='reject'))return false;
 const decision=$('library-decision').value,rating=$('library-rating').value,comment=$('library-comment').value,commentText=$('library-comment-text').value.trim().toLocaleLowerCase();
 if(decision==='none'&&r.decision||!['all','none'].includes(decision)&&decision!==r.decision)return false;
 if(rating==='none'&&r.rating||rating==='rated'&&!r.rating||rating.startsWith('ge')&&r.rating<Number(rating.slice(2))||/^[1-5]$/.test(rating)&&r.rating!==Number(rating))return false;
 if(comment==='yes'&&!hasComment(r)||comment==='no'&&hasComment(r))return false;
 return !commentText||(r.comment||'').toLocaleLowerCase().includes(commentText);
}
function orderedTracks(){
 const mode=$('library-sort').value,positions=new Map(manifest.tracks.map((t,i)=>[t.id,i]));
 const date=r=>hasReview(r)?Date.parse(r.updatedAt)||0:0;
 const measured=(a,b,direction)=>!a&&!b?0:!a?1:!b?-1:direction*(a-b);
 return [...manifest.tracks].sort((a,b)=>{
  const x=reviews[a.id]||empty(),y=reviews[b.id]||empty();let order=0;
  if(mode==='rating-desc'||mode==='rating-asc')order=measured(x.rating,y.rating,mode==='rating-desc'?-1:1);
  else if(mode==='unreviewed-first')order=Number(hasReview(x))-Number(hasReview(y));
  else if(mode==='reviewed-first')order=Number(hasReview(y))-Number(hasReview(x));
  else if(mode==='comment-first')order=Number(hasComment(y))-Number(hasComment(x));
  else if(mode==='decision'){const rank={keep:0,revise:1,reject:2,'':3};order=rank[x.decision]-rank[y.decision];}
  else if(mode==='updated-desc'||mode==='updated-asc')order=measured(date(x),date(y),mode==='updated-desc'?-1:1);
  else if(mode==='title')order=blindMode?blindCode(a.id).localeCompare(blindCode(b.id)):a.title.localeCompare(b.title,'ru',{numeric:true,sensitivity:'base'});
  return order||(blindMode?blindHash(a.id)-blindHash(b.id):positions.get(a.id)-positions.get(b.id));
 });
}
function visibleTracks(){return [...document.querySelectorAll('.family:not([hidden]) [data-track]')].map(b=>manifest.tracks.find(t=>t.id===b.dataset.track));}
function selectionFilterNotice(){if(current)$('selection-filter-note').hidden=visible(current,document.querySelector('.catalog-filter [aria-pressed=true]')?.dataset.source||'all');}
function filter(source=document.querySelector('.catalog-filter [aria-pressed=true]')?.dataset.source||'all'){
 if(!manifest)return;
 for(const b of document.querySelectorAll('.catalog-filter button'))b.setAttribute('aria-pressed',String(b.dataset.source===source));
 let count=0;
 const cards=new Map([...document.querySelectorAll('.family')].map(card=>[card.querySelector('[data-track]').dataset.track,card]));
 let previous=document.querySelector('.catalog-filter');
 for(const track of orderedTracks()){
  const card=cards.get(track.id);if(!card)continue;
  // Move existing cards only; selecting and filtering never rebuild the player or list.
  if(previous.nextElementSibling!==card)previous.after(card);previous=card;
  card.hidden=!visible(track,source);
  if(!card.hidden)card.querySelector('.number').textContent=String(++count).padStart(2,'0');
 }
 ui($('visible-count'),()=>t(`Показано ${count} / ${manifest.tracks.length}`));
 $('filter-empty').hidden=!!count;selectionFilterNotice();saveFilters(source);
}
function showError(message){ui($('error'),()=>t(message));$('error').hidden=!message;}
function currentReview(){return reviews[current.id]||=empty();}
function backup(){try{localStorage.setItem(backupKey,JSON.stringify({batch:manifest.batch,tracks:reviews,pending:[...pending]}));}catch{showError('Не удалось записать резервную копию в браузер. Отзывы сохраняются на сервер; перед закрытием можно скачать JSON.');}}
function status(){
 if(!current)return;
 const id=current.id,r=currentReview();
 ui($('save-status'),()=>t(conflicts.has(id)?'Конфликт с другой вкладкой. Ваш текст сохранён локально.':saveErrors.has(id)?'Не удалось сохранить: '+saveErrors.get(id):pending.has(id)?'Сохраняем отзыв…':r.revision?'Сохранено на этом компьютере':'Отзыв сохранится автоматически'));
 $('retry').hidden=!(saveErrors.has(id)||conflicts.has(id));
 ui($('retry'),()=>t(conflicts.has(id)?'Сохранить мою версию поверх':'Повторить сохранение'));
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
 saving=false;backup();status();filter();
 if([...pending].some(id=>!saveErrors.has(id)&&!conflicts.has(id)))timer=setTimeout(flush,150);
}
function changed(){
 pending.add(current.id);saveErrors.delete(current.id);backup();updateMarks();status();clearTimeout(timer);timer=setTimeout(flush,500);
}
function updateMarks(){
 let count=0;
 for(const track of manifest.tracks){
  const r=reviews[track.id]||empty(),reviewed=hasReview(r);if(reviewed)count++;
  const button=document.querySelector(`[data-track="${track.id}"]`);
  ui(button.querySelector('.review-mark'),()=>[t(decisions[r.decision]||''),r.rating?`${r.rating}/5`:'',r.comment.trim()?t('комментарий'):''].filter(Boolean).join(' · ')||t('Без отзыва'));
 }
 ui($('review-count'),()=>t(`Размечено ${count} / ${manifest.tracks.length}`));
 filter();
}
function renderCatalog(){
 const groups=manifest.tracks.map(track=>[track]);let number=0;
 for(const tracks of groups){
  const section=document.createElement('article');section.className='family';section.dataset.source=tracks[0].source;
  const heading=document.createElement('div');heading.className='family-head';
  const index=document.createElement('span');index.className='number';index.textContent=String(++number).padStart(2,'0');
  const title=document.createElement('h3');title.dataset.trackTitle=tracks[0].id;title.dataset.realTitle=tracks[0].title;title.textContent=blindMode?t('Слепой образец · {code}',{code:blindCode(tracks[0].id)}):tracks[0].title;heading.append(index,title);
  const brief=document.createElement('p');brief.dataset.blindHide='1';brief.hidden=blindMode;brief.textContent=tracks[0].brief;
  const variants=document.createElement('div');variants.className='variants';
  for(const track of tracks){
   const button=document.createElement('button');button.className='variant';button.dataset.track=track.id;button.setAttribute('aria-pressed','false');ui(button,()=>blindMode?t('Слепой образец · {code}',{code:blindCode(track.id)}):t('{title}, вариант {variant}',{title:track.title,variant:track.variant}),{},'aria-label');
   const mark=document.createElement('span');mark.className='mark';mark.textContent='▷';
   const text=document.createElement('span'),strong=document.createElement('strong');ui(strong,()=>blindMode?t('Образец {code}',{code:blindCode(track.id)}):t(track.variantLabel||`Вариант ${track.variant}`));
   const meta=document.createElement('small');ui(meta,()=>blindMode?time(track.duration):t(`${time(track.preferredRenderer==='original'?track.originalDuration:track.duration)} · ${tempo(track.bpm)} BPM · ${track.meter}`));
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
 if(current.loopStart>0&&current.loopStart<current.duration){
  const lx=current.loopStart/current.duration*width;
  ctx.save();ctx.strokeStyle='rgba(233,187,120,0.65)';ctx.lineWidth=1.2;ctx.setLineDash([4,3]);
  ctx.beginPath();ctx.moveTo(lx,0);ctx.lineTo(lx,height);ctx.stroke();ctx.restore();
 }
 for(const n of current.notes){if($('renderer').value==='lead'&&n.channel!==0)continue;ctx.fillStyle=colors[n.channel];ctx.globalAlpha=n.channel===0?.95:.65;ctx.fillRect(n.start/current.duration*width,height-(n.pitch-min)/(max-min)*height,Math.max(1,n.duration/current.duration*width),2.5);}ctx.globalAlpha=1;
}
function updateTransport(){
 if(!current)return;
 ui($('play'),()=>t(audio.paused?'▶ Слушать':'Ⅱ Пауза'));
 for(const b of document.querySelectorAll('[data-track]')){const active=b.dataset.track===current.id;b.setAttribute('aria-pressed',String(active));b.querySelector('.mark').textContent=active&&!audio.paused?'Ⅱ':'▷';}
}
const customLoop=()=>Boolean($('loop').checked&&current?.loopStart>0&&loadedRenderer!=='original');
let loopRaf=0;
function watchLoop(){
 cancelAnimationFrame(loopRaf);
 if(audio.paused||!customLoop())return;
 const d=duration();
 if(d>current.loopStart+1&&audio.currentTime>=d-.018){audio.currentTime=current.loopStart;}
 loopRaf=requestAnimationFrame(watchLoop);
}
function syncLoopMode(){audio.loop=Boolean($('loop').checked&&!customLoop());watchLoop();}
function updatePosition(){
 if(!current)return;
 if(customLoop()&&!audio.paused&&duration()>current.loopStart+1&&audio.currentTime>=duration()-.035){audio.currentTime=current.loopStart;}
 const seconds=Number.isFinite(audio.currentTime)?audio.currentTime:0;
 ui($('current'),()=>t(time(seconds)));$('seek').value=seconds;$('playhead').style.left=Math.min(100,seconds/duration()*100)+'%';
 ui($('seek'),'{position} из {duration}',{position:time(seconds),duration:time(duration())},'aria-valuetext');
}
function updateReview(){
 const r=currentReview();$('comment').value=r.comment;
 for(const b of $('decisions').children)b.setAttribute('aria-pressed',String(b.dataset.decision===r.decision));
 for(const b of $('ratings').children)b.setAttribute('aria-pressed',String(Number(b.dataset.rating)===r.rating));status();
}
async function play(){
 try{await audio.play();ui($('audio-status'),()=>t(''));}catch(error){if(error.name!=='AbortError')ui($('audio-status'),()=>t('Не удалось включить звук. Нажмите «Слушать» ещё раз. '+error.message));}updateTransport();
}
function paintCardTitles(){
 for(const node of document.querySelectorAll('[data-track-title]')){
  const id=node.dataset.trackTitle;
  node.textContent=blindMode?t('Слепой образец · {code}',{code:blindCode(id)}):node.dataset.realTitle;
 }
}
function syncBlindUI(){
 const toggle=$('blind-mode');if(toggle)toggle.setAttribute('aria-pressed',String(blindMode));
 for(const el of document.querySelectorAll('[data-blind-hide]'))el.hidden=blindMode;
 if($('library-model')){if(blindMode)$('library-model').value='all';$('library-model').hidden=blindMode;}
 if($('library-search'))$('library-search').hidden=blindMode;
 if(manifest){
  const aceBtn=document.querySelector('[data-source="ace-step"]'),skyBtn=document.querySelector('[data-source="skytnt"]'),herBtn=document.querySelector('[data-source="dizzy-heritage"]');
  if(aceBtn)aceBtn.hidden=blindMode||!manifest.tracks.some(t=>t.source==='ace-step');
  if(skyBtn)skyBtn.hidden=blindMode;
  if(herBtn)herBtn.hidden=blindMode||!manifest.tracks.some(t=>t.source==='dizzy-heritage');
 }
 if($('track-export'))$('track-export').hidden=blindMode;
 if($('technical-details'))$('technical-details').hidden=blindMode;
 if($('prompt-details'))$('prompt-details').hidden=blindMode||!current?.promptCaption;
 if(origRendererOption){
  if(blindMode){
   if($('renderer').value==='original'&&current){$('renderer').value='ayumi';rendererPreference='ayumi';$('renderer').dispatchEvent(new Event('change'));}
   origRendererOption.remove();
  }else{
   if(!origRendererOption.isConnected)$('renderer').append(origRendererOption);
   origRendererOption.hidden=false;
   origRendererOption.disabled=!current?.files.original;
  }
 }
 if(current)history.replaceState(null,'',location.pathname+location.search+'#'+(blindMode?'blind-'+blindCode(current.id):current.id));
 paintCardTitles();
 setLanguage(getLanguage());
 if(manifest)filter();
}
function select(id,autoplay=false){
 id=resolveTrackId(id);
 const next=manifest.tracks.find(t=>t.id===id);if(!next)return;
 if(current?.id===id){if(autoplay){if(audio.paused)play();else audio.pause();}return;}
 const token=++changeToken;audio.pause();current=next;
 const pref=blindMode&&rendererPreference==='original'?'ayumi':rendererPreference;
 const desired=pref||(blindMode?'ayumi':current.preferredRenderer)||'ayumi';
 $('renderer').value=current.files[desired]?desired:'ayumi';
 if(origRendererOption){
  if(blindMode)origRendererOption.remove();
  else{if(!origRendererOption.isConnected)$('renderer').append(origRendererOption);origRendererOption.hidden=false;origRendererOption.disabled=!current.files.original;}
 }
 $('renderer').querySelector('[value=lead]').disabled=!current.files.lead;
 if(['original','lead'].includes($('renderer').value)&&(!current.files[$('renderer').value]||blindMode&&$('renderer').value==='original'))$('renderer').value='ayumi';
 loadedRenderer=$('renderer').value;
 audio.src='/media/'+(current.files[$('renderer').value]||current.files.audio);audio.load();syncLoopMode();
 history.replaceState(null,'',location.pathname+location.search+'#'+(blindMode?'blind-'+blindCode(id):id));$('listen').hidden=false;
 if($('track-export'))$('track-export').hidden=blindMode;
 if($('technical-details'))$('technical-details').hidden=blindMode;
 ui($('track-title'),()=>{if(blindMode)return t('Слепой образец · {code}',{code:blindCode(current.id)});const variant=current.variantLabel||current.variant;return current.title.endsWith(' · '+variant)?current.title:`${current.title} · ${t(variant)}`;});
 ui($('track-meta'),()=>blindMode?t('Слепое прослушивание · три канала AY'):`${current.tags.join(' / ')} · ${tempo(current.bpm)} BPM · ${current.meter}`);
 ui($('source-note'),()=>{
  const parts=[];
  if(current.round==='02')parts.push(t('Новая партия после разметки. Автоотбор проверяет дефекты; музыкальное качество ещё нужно оценить.'));
  if(current.round==='03')parts.push(t('Новая проба: простые мелодии по Seeds. По умолчанию — исходное аудио ACE. A: описание подробнее; B: короткий запрос.'));
  if(Number(current.round)>=4)parts.push(t('Полная аранжировка с ровным пульсом, без принудительной концовки. Автоотбор проверяет дефекты; музыкальное качество нужно оценить на слух.'));
  if(current.adaptationStatus==='flagged-draft')parts.push(t(current.arrangementKind==='melody-only'?'В AY-переносе есть сомнительные ноты: сопровождение не добавлено.':'Черновой перенос содержит сомнительные места: их нужно проверить на слух.'));
  if(current.lineage)parts.push(t('Наследие: {lineage}.',{lineage:current.lineage}));
  if(current.formSummary)parts.push(t('Форма: {form}.',{form:current.formSummary}));
  if(current.loopStart>0)parts.push(t('Бесшовное кольцо с {time}.',{time:time(current.loopStart)}));
  if(current.transcription)parts.push(t('Для AY взят фрагмент исходной записи с {seconds} с; распознавание нот может ошибаться.',{seconds:current.transcription.sourceWindowStart.toFixed(2)}));
  return parts.join(' ');
 });
 $('prompt-details').hidden=blindMode||!current.promptCaption;
 $('prompt-caption').textContent=current.promptCaption||'';
 ui($('prompt-source'),()=>t(current.seedPromptFile?`По описанию Music/Seeds/${current.seedPromptFile}. Исходный MIDI в генерацию ACE не подавался.`:''));
 ui($('duration'),()=>t(time(current.duration)));$('seek').max=current.duration;$('seek').value=0;ui($('audio-status'),()=>t(''));
 $('downloads').replaceChildren();
 for(const [key,label] of [['ayumi','WAV: Ayumi'],['lead','WAV: только мелодия'],['audio','WAV: игровой YM'],['original','Исходное аудио ACE'],['ym','AY / YM'],['midi','MIDI: 3 канала'],['cues','Синхронизация сцен'],['raw',current.source==='ace-step'?'MIDI: распознанная мелодия':'MIDI модели'],['primer','MIDI-зачин'],['seed','Исходный Music/Seeds']]){
  if(!current.files[key])continue;
  const a=document.createElement('a');ui(a,()=>t(label));a.href='/media/'+current.files[key];a.download=current.files[key];$('downloads').append(a);
 }
 ui($('parameters'),()=>t(`${current.stats.sourceNotes} нот в аранжировке · ${current.stats.clock.toLocaleString(getLanguage())} Гц · регистры ${current.stats.registerRate} Гц · seed ${current.seed}`));
 ui($('track-method'),()=>{
  if(current.round==='03')return ['ACE получила только музыкальное описание. A и B используют одинаковый seed; отличается подробность запроса. Ноты для AY распознаны отдельно и выровнены по сетке. Первая нота не заменялась, новая концовка не сочинялась.',current.arrangementKind==='melody-only'?'Из-за расхождения с заданным ладом сохранена только извлечённая мелодия, без добавленного сопровождения.':'Бас и тихие ответы добавлены отдельно; можно отключить их в режиме «Только мелодия».','Эти фрагменты пока не являются готовыми игровыми циклами.'].map(key=>t(key)).join(' ');
  if(Number(current.round)>=4)return t(current.source==='ace-step'?'ACE получила музыкальное описание. Ноты распознаны отдельно; бас и тихие ответы для AY добавлены после распознавания. Первые и последние ноты не подменялись. Исходная запись доступна для сравнения.':'SkyTNT продолжила нотный зачин. Применён отбор по паузам, повторам и скачкам; сопровождение добавлено отдельно. Ритм ограничен ровными восьмыми и четвертями. Принудительной новой концовки нет.');
  return t(current.source==='ace-step'?'ACE-Step сгенерировала аудио. Ведущая мелодия извлечена в MIDI; ритм выровнен, сопровождение и каденция добавлены отдельно. Исходное аудио доступно в переключателе звучания.':current.round==='02'?'SkyTNT сгенерировала ведущий голос. Отобраны варианты без длинных провалов и чрезмерных повторов; ритм, сопровождение и каденция обработаны отдельно. Исходный MIDI сохранён.':'Продолжение модели сведено в три канала. Исходный MIDI содержит также короткий зачин. Зацикливание этой первой подборки черновое.');
 });
 updateReview();updateTransport();updatePosition();drawRoll();
 selectionFilterNotice();
 window.dispatchEvent(new CustomEvent('ai4ay:select',{detail:current}));
 if(autoplay&&token===changeToken)play();
}
async function start(){
 try{
  const [m,f]=await Promise.all([fetch('/media/manifest.json'),fetch('/api/feedback')]);if(!m.ok||!f.ok)throw Error('Сервер не отдал подборку или отзывы.');
  manifest=await m.json();const state=await f.json();if(state.batch!==manifest.batch)throw Error('Подборка и отзывы имеют разные версии.');
  serverReviews=state.tracks;reviews=clone(serverReviews);backupKey='ai4ay:music-review:'+manifest.batch;
  try{
   const local=JSON.parse(localStorage.getItem(backupKey)||'null');
   if(local?.batch===manifest.batch)for(const id of local.pending||[]){
    if(!manifest.tracks.some(t=>t.id===id)||!local.tracks[id])continue;
    const r=local.tracks[id],remote=serverReviews[id]||empty();if(same(r,remote))continue;
    reviews[id]=r;pending.add(id);if(r.revision!==remote.revision)conflicts.add(id);
   }
  }catch{/* Disk copy remains authoritative when the optional browser backup is unavailable. */}
  if(manifest.defaultSource){const latest=document.createElement('button');latest.dataset.source=manifest.defaultSource;ui(latest,()=>t('Последняя партия'));latest.setAttribute('aria-pressed','false');document.querySelector('.catalog-filter').prepend(latest);}
  renderCatalog();const initialSource=restoreFilters();filter(initialSource);updateMarks();ui($('summary'),()=>t(manifest.tracks.length?`${manifest.tracks.length} вариантов · исходное аудио и перенос в AY`:'Библиотека пуста. Создайте первую партию.'));
  for(const button of document.querySelectorAll('.catalog-filter [data-source^="round-"]'))button.hidden=!manifest.tracks.some(t=>matches(t,button.dataset.source));
  document.querySelector('[data-source="ace-step"]').hidden=!manifest.tracks.some(t=>t.source==='ace-step');
  const heritageBtn=document.querySelector('[data-source="dizzy-heritage"]');
  if(heritageBtn)heritageBtn.hidden=!manifest.tracks.some(t=>t.source==='dizzy-heritage');
  $('export').disabled=false;
  syncBlindUI();
  if(manifest.tracks.length){const target=resolveTrackId(location.hash.slice(1));select(target||visibleTracks()[0]?.id||manifest.tracks[0].id);if(!current)select(visibleTracks()[0]?.id||manifest.tracks[0].id);}else $('generator-panel').open=true;
  if(pending.size)flush();
 }catch(error){showError('Не удалось загрузить музыкальную подборку: '+error.message);ui($('summary'),()=>t('Подборка недоступна'));}
}
$('play').addEventListener('click',()=>audio.paused?play():audio.pause());
for(const [id,direction] of [['prev',-1],['next',1]])$(id).addEventListener('click',()=>{
 const tracks=visibleTracks(),index=tracks.indexOf(current);if(!tracks.length)return;
 const next=index<0?(direction>0?0:tracks.length-1):(index+direction+tracks.length)%tracks.length;
 select(tracks[next].id,!audio.paused);
});
$('loop').addEventListener('change',()=>syncLoopMode());
$('renderer').addEventListener('change',()=>{
 if(!current)return;
 const wasPlaying=!audio.paused,token=++changeToken,newRenderer=$('renderer').value,offset=current.transcription?.sourceWindowStart||0;
 rendererPreference=newRenderer;
 const position=audio.currentTime-(loadedRenderer==='original'?offset:0)+(newRenderer==='original'?offset:0);
 loadedRenderer=newRenderer;
 audio.pause();audio.src='/media/'+(current.files[$('renderer').value]||current.files.audio);audio.load();syncLoopMode();
 drawRoll();
 audio.addEventListener('loadedmetadata',()=>{if(token!==changeToken)return;audio.currentTime=Math.max(0,Math.min(position,duration()-.01));if(wasPlaying)play();},{once:true});
});
document.querySelector('.catalog-filter').addEventListener('click',event=>{
 const source=event.target.dataset.source;if(!source)return;
 filter(source);
});
for(const id of filterFields)$(id).addEventListener($(id).tagName==='INPUT'?'input':'change',()=>filter());
$('blind-mode')?.addEventListener('click',()=>{
 blindMode=!blindMode;
 try{localStorage.setItem('ai4ay:blind',blindMode?'1':'0');}catch{}
 if(!blindMode&&location.search.includes('blind=1'))history.replaceState(null,'',location.pathname+(current?'#'+current.id:''));
 syncBlindUI();
});
window.addEventListener('ai4ay:language',paintCardTitles);
$('library-reset').addEventListener('click',()=>{for(const id of filterFields){const field=$(id);field.value=field.tagName==='SELECT'?field.options[0].value:'';}filter('all');});
audio.volume=.5;
let stereoCtx=null,stereoGains=null;
function applyStereoStage(mode){
 if(location.protocol==='file:')return;
 if(!stereoCtx){
  if(mode==='stereo')return;
  const Ctx=window.AudioContext||window.webkitAudioContext;if(!Ctx)return;
  stereoCtx=new Ctx();
  const src=stereoCtx.createMediaElementSource(audio),split=stereoCtx.createChannelSplitter(2),merge=stereoCtx.createChannelMerger(2);
  const gLL=stereoCtx.createGain(),gLR=stereoCtx.createGain(),gRL=stereoCtx.createGain(),gRR=stereoCtx.createGain();
  split.connect(gLL,0);split.connect(gLR,0);split.connect(gRL,1);split.connect(gRR,1);
  gLL.connect(merge,0,0);gRL.connect(merge,0,0);gLR.connect(merge,0,1);gRR.connect(merge,0,1);
  src.connect(split);merge.connect(stereoCtx.destination);
  stereoGains={gLL,gLR,gRL,gRR};
 }
 if(stereoCtx.state==='suspended')stereoCtx.resume().catch(()=>{});
 const m=mode==='mono'?[0.5,0.5,0.5,0.5]:mode==='narrow'?[0.78,0.22,0.22,0.78]:[1,0,0,1];
 stereoGains.gLL.gain.value=m[0];stereoGains.gRL.gain.value=m[1];
 stereoGains.gLR.gain.value=m[2];stereoGains.gRR.gain.value=m[3];
}
if($('stereo-stage')){
 try{const savedStage=localStorage.getItem('ai4ay:stereo-stage');if(['stereo','narrow','mono'].includes(savedStage))$('stereo-stage').value=savedStage;}catch{}
 $('stereo-stage').addEventListener('change',()=>{const v=$('stereo-stage').value;try{localStorage.setItem('ai4ay:stereo-stage',v);}catch{}applyStereoStage(v);});
 audio.addEventListener('play',()=>{if($('stereo-stage').value!=='stereo')applyStereoStage($('stereo-stage').value);else if(stereoCtx?.state==='suspended')stereoCtx.resume().catch(()=>{});});
}
$('volume').addEventListener('input',()=>{audio.volume=Number($('volume').value)/100;ui($('volume-value'),()=>t($('volume').value+'%'));});
$('seek').addEventListener('input',()=>{audio.currentTime=Number($('seek').value);updatePosition();});
$('roll').addEventListener('click',event=>{const box=$('roll').getBoundingClientRect();audio.currentTime=(event.clientX-box.left)/box.width*duration();updatePosition();});
audio.addEventListener('loadedmetadata',()=>{$('seek').max=duration();ui($('duration'),()=>t(time(duration())));$('roll').style.opacity=$('renderer').value==='original'?'0.15':'1';ui($('roll'),() =>t($('renderer').value==='original'?'Исходное аудио ACE: нотная разметка относится к AY-аранжировке':'Ноты трёх каналов'),{},'aria-label');updatePosition();});
audio.addEventListener('timeupdate',updatePosition);
audio.addEventListener('play',()=>{updateTransport();watchLoop();});
audio.addEventListener('pause',()=>{cancelAnimationFrame(loopRaf);updateTransport();});
audio.addEventListener('ended',()=>{if(customLoop()){audio.currentTime=current.loopStart;play();}else updateTransport();});
audio.addEventListener('waiting',()=>{ui($('audio-status'),()=>t('Загружаем звук…'));});audio.addEventListener('playing',()=>{ui($('audio-status'),()=>t(''));});
audio.addEventListener('error',()=>{ui($('audio-status'),()=>t('Не удалось загрузить запись. Проверьте, что сервер запущен.'));});
$('decisions').addEventListener('click',event=>{const value=event.target.dataset.decision;if(!value)return;const r=currentReview();r.decision=r.decision===value?'':value;updateReview();changed();});
$('ratings').addEventListener('click',event=>{const value=Number(event.target.dataset.rating);if(!value)return;const r=currentReview();r.rating=r.rating===value?0:value;updateReview();changed();});
$('comment').addEventListener('input',()=>{currentReview().comment=$('comment').value;changed();});
$('timestamp').addEventListener('click',()=>{const field=$('comment'),mode=$('renderer').value;field.setRangeText(`[${mode==='original'?'ACE ':mode==='lead'?t('Мелодия '):''}${time(audio.currentTime)}] `,field.selectionStart,field.selectionEnd,'end');currentReview().comment=field.value;changed();field.focus();});
$('retry').addEventListener('click',async()=>{
 const id=current.id;
 if(conflicts.has(id)){
  try{const response=await fetch('/api/feedback');if(!response.ok)throw Error(response.statusText);const state=await response.json();reviews[id].revision=state.tracks[id]?.revision||0;conflicts.delete(id);}catch(error){saveErrors.set(id,error.message);status();return;}
 }
 saveErrors.delete(id);flush();
});
$('export').addEventListener('click',()=>{
 const data={format:'ai4ay-feedback',version:1,batch:manifest.batch,exportedAt:new Date().toISOString(),tracks:reviews};
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));a.download=`ai4ay-reviews-${new Date().toISOString().slice(0,10)}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
});
$('copy-link').addEventListener('click',async()=>{try{await navigator.clipboard.writeText(location.href);ui($('copy-link'),()=>t('Ссылка скопирована'));setTimeout(()=>ui($('copy-link'),()=>t('Ссылка на вариант',1500)));}catch{showError('Скопируйте адрес страницы из адресной строки: '+location.href);}});
document.addEventListener('keydown',event=>{if(event.code==='Space'&&!event.repeat&&!['INPUT','TEXTAREA','BUTTON','SUMMARY','A','SELECT'].includes(event.target.tagName)&&!event.target.isContentEditable&&current){event.preventDefault();audio.paused?play():audio.pause();}});
window.addEventListener('hashchange',()=>{if(manifest)select(location.hash.slice(1));});
window.addEventListener('resize',drawRoll);
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden')flush();});
window.addEventListener('online',()=>{saveErrors.clear();flush();});
window.addEventListener('beforeunload',event=>{if(pending.size){backup();flush();event.preventDefault();event.returnValue='';}});
window.ai4ay={get current(){return current;},get reviews(){return reviews;},get manifest(){return manifest;},filter:()=>filter(),async settle(){const until=Date.now()+15000;while(pending.size){if(conflicts.size||saveErrors.size)throw Error('Сначала сохраните отзыв или разрешите конфликт вкладок.');await flush();if(Date.now()>until)throw Error('Отзыв ещё не сохранён. Повторите экспорт.');await new Promise(r=>setTimeout(r,100));}}};
start();
