import {readFile,writeFile,rename,unlink} from 'node:fs/promises';
import {basename} from 'node:path';
export async function report(completed,total,item=''){
 const path=process.env.AI4AY_PROGRESS;if(!path){console.log('AI4AY_PROGRESS '+JSON.stringify({key:basename(process.argv[1]||'','.mjs'),completed,total,item,activity:'',updatedAt:new Date().toISOString()}));return;}
 const temp=path+'.'+process.pid+'.tmp';
 try{
  const state=JSON.parse(await readFile(path,'utf8'));
  await writeFile(temp,JSON.stringify({...state,completed,total,item,activity:'',updatedAt:new Date().toISOString()}));await rename(temp,path);
 }catch{}finally{await unlink(temp).catch(()=>{});}
}
