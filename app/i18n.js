import english from './i18n.json' with {type:'json'};
// Russian source keys preserve historical API messages; UI defaults to English.
// tools/build_interface.py inlines this catalog into the served entry point.
const bindings=new WeakMap();
const russian=new Map(Object.entries(english).filter(([key])=>/[А-Яа-яЁё]/.test(key)).map(([key,value])=>[value,key]));
// Copy legacy preferences once; keep the originals for older open tabs.
try{for(const key of Object.keys(localStorage)){
 const next=key.startsWith('musiclab:')?'ai4ay:'+key.slice(9):key.startsWith('looking-glass:music-review:')?'ai4ay:music-review:'+key.slice('looking-glass:music-review:'.length):null;
 if(next&&localStorage.getItem(next)===null)localStorage.setItem(next,localStorage.getItem(key));
}}catch{}
let language='en';try{if(localStorage.getItem('ai4ay:language')==='ru')language='ru';}catch{}
export const getLanguage=()=>language;
const escape=value=>value.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
const templates=Object.entries(english).filter(([key])=>/[А-Яа-яЁё]/.test(key)&&/\{\w+\}/.test(key)).map(([key,value])=>{
 const names=[];let last=0,pattern='^';
 for(const match of key.matchAll(/\{(\w+)\}/g)){pattern+=escape(key.slice(last,match.index))+'([\\s\\S]+?)';names.push(match[1]);last=match.index+match[0].length;}
 return {pattern:new RegExp(pattern+escape(key.slice(last))+'$'),names,value};
});
export function t(key,params={}){
 if(typeof key==='function')return key();
 key=String(key??'');let result=key;
 if(language==='en'){
  if(Object.hasOwn(english,key))result=english[key];
  else if(Object.hasOwn(english,key.trim()))result=key.replace(key.trim(),english[key.trim()]);
  else for(const entry of templates){const match=key.match(entry.pattern);if(match){result=entry.value;params={...Object.fromEntries(entry.names.map((name,i)=>[name,['error','stage'].includes(name)?t(match[i+1]):match[i+1]])),...params};break;}}
 }else if(russian.has(key))result=russian.get(key);
 return result.replace(/\{(\w+)\}/g,(token,name)=>Object.hasOwn(params,name)?String(typeof params[name]==='function'?params[name]():params[name]):token);
}
function paint(element,binding){const value=t(binding.key,binding.params);if(binding.attr)element.setAttribute(binding.attr,value);else element.textContent=value;}
export function ui(element,key,params={},attr=null){
 if(typeof element==='string')element=document.getElementById(element);
 const all=bindings.get(element)||new Map();all.set(attr||'text',{key,params,attr});bindings.set(element,all);element.dataset.i18nLive='';
 if(!attr)element.removeAttribute('data-i18n');paint(element,all.get(attr||'text'));
}
function apply(){
 document.documentElement.lang=language;
 for(const element of document.querySelectorAll('[data-i18n]'))element.textContent=t(element.dataset.i18n);
 for(const attr of ['title','placeholder','aria-label'])for(const element of document.querySelectorAll('[data-i18n-'+attr+']'))element.setAttribute(attr,t(element.getAttribute('data-i18n-'+attr)));
 for(const element of document.querySelectorAll('[data-i18n-value]')){
  if(element.dataset.i18nDirty!=='true')element.value=t(element.dataset.i18nValue);
 }
 for(const element of document.querySelectorAll('[data-i18n-live]'))for(const binding of bindings.get(element)?.values()||[])paint(element,binding);
 const selector=document.getElementById('ui-language');if(selector)selector.value=language;
}
export function setLanguage(value){if(!['en','ru'].includes(value))return;language=value;try{localStorage.setItem('ai4ay:language',language);}catch{}apply();window.dispatchEvent(new CustomEvent('ai4ay:language',{detail:language}));}
for(const element of document.querySelectorAll('[data-i18n-value]'))element.addEventListener('input',()=>element.dataset.i18nDirty='true');
document.getElementById('ui-language')?.addEventListener('change',event=>setLanguage(event.target.value));
apply();
