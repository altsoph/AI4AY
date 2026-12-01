import {readFile,readdir,mkdir,writeFile,copyFile} from 'node:fs/promises';
import {resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {readYM,renderYM} from '../../synthesis/ym.js';
import {report} from './progress.mjs';
const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..'),lab=resolve(root,'data'),dest=resolve(process.env.MUSIC_BUILD_DEST||resolve(lab,'public')),input=resolve(process.env.MUSIC_BUILD_SOURCE||resolve(lab,'generated'));
await mkdir(dest,{recursive:true});
const clock=1773400,rate=50;
const vlq=n=>{const bytes=[n&127];while(n>>>=7)bytes.unshift((n&127)|128);return bytes;};
function midi(notes,bpm,seconds,meter){
 const tracks=[[{t:0,bytes:[255,81,3,...[16,8,0].map(s=>Math.round(60e6/bpm)>>s&255)]},{t:0,bytes:[255,88,4,meter[0],Math.log2(meter[1]),24,8]}]];
 for(let c=0;c<3;c++){
  const name=Buffer.from(['AY A - melody','AY B - accompaniment','AY C - bass'][c]);
  const events=[{t:0,bytes:[255,3,name.length,...name]},{t:0,bytes:[192+c,80]}];
  for(const n of notes.filter(n=>n.channel===c)){const t=Math.round(n.start*bpm/60*480),end=Math.max(t+1,Math.round((n.start+n.duration)*bpm/60*480));events.push({t,bytes:[144+c,n.pitch,80]},{t:end,bytes:[128+c,n.pitch,0]});}
  tracks.push(events);
 }
 const chunks=tracks.map(events=>{
  events.sort((a,b)=>a.t-b.t||((a.bytes[0]&240)===128?-1:0)-((b.bytes[0]&240)===128?-1:0));const bytes=[];let last=0;
  for(const e of events){bytes.push(...vlq(e.t-last),...e.bytes);last=e.t;}bytes.push(...vlq(Math.max(0,Math.round(seconds*bpm/60*480)-last)),255,47,0);
  const h=Buffer.alloc(8);h.write('MTrk');h.writeUInt32BE(bytes.length,4);return Buffer.concat([h,Buffer.from(bytes)]);
 });
 const h=Buffer.alloc(14);h.write('MThd');h.writeUInt32BE(6,4);h.writeUInt16BE(1,8);h.writeUInt16BE(tracks.length,10);h.writeUInt16BE(480,12);return Buffer.concat([h,...chunks]);
}
function ym(registers,title,model){
 const count=registers.length/14,h=Buffer.alloc(34);h.write('YM6!LeOnArD!');h.writeUInt32BE(count,12);h.writeUInt32BE(1,16);h.writeUInt32BE(clock,22);h.writeUInt16BE(rate,26);
 const strings=Buffer.from(title+'\0'+model+'; Looking Glass arrangement\0Three PSG channels, no samples, 50 Hz\0','ascii'),data=Buffer.alloc(count*16);
 for(let c=0;c<16;c++)for(let f=0;f<count;f++)data[c*count+f]=c<14?registers[f*14+c]:0;
 return Buffer.concat([h,strings,data,Buffer.from('End!')]);
}
function wav(pcm,rate,gain){const b=Buffer.alloc(44+pcm.length*2);b.write('RIFF');b.writeUInt32LE(b.length-8,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);b.writeUInt16LE(1,20);b.writeUInt16LE(1,22);b.writeUInt32LE(rate,24);b.writeUInt32LE(rate*2,28);b.writeUInt16LE(2,32);b.writeUInt16LE(16,34);b.write('data',36);b.writeUInt32LE(pcm.length*2,40);for(let i=0;i<pcm.length;i++)b.writeInt16LE(Math.max(-32768,Math.min(32767,Math.round(pcm[i]*gain))),44+i*2);return b;}
const catalog=[];
const sourceFiles=(await readdir(input)).filter(f=>f.endsWith('.json')).sort();let processed=0;await report(0,sourceFiles.length);
for(const file of sourceFiles){
 await report(processed++,sourceFiles.length,file.replace(/\.json$/,''));
 const raw=JSON.parse(await readFile(resolve(input,file),'utf8'));
 if(Number(raw.round)>=4&&!raw.reviewQC?.pass&&process.env.MUSIC_PUBLISH_FAILED!=='1'){console.log('Retained unpublished QC failure:',raw.id);continue;}
 const s=raw.style,beat=60/s.bpm,bar=s.meter[0]*4/s.meter[1],start=raw.promptTicks/raw.ppq;
 const available=Math.max(raw.durationBeats||0,Math.max(...raw.notes.map(n=>(n.t+n.duration)/raw.ppq))-start);
 const targetBars=s.targetBars||(s.source==='Music/Seeds'?16:Math.round(48/(beat*bar)));
 const bars=Math.min(Math.floor(available/bar),targetBars),seconds=bars*bar*beat,frames=Math.floor(seconds*rate);
 if(seconds<8)throw Error(raw.id+' generated too short a continuation: '+seconds);
 const notes=raw.notes.filter(n=>n.t/raw.ppq>=start&&n.t/raw.ppq<start+bars*bar&&n.channel<3).map((n,id)=>{
  let pitch=n.pitch;while(pitch<36)pitch+=12;while(pitch>95)pitch-=12;
  return {...n,id,pitch,start:Math.round((n.t/raw.ppq-start)*beat*rate),end:Math.min(frames,Math.round(((n.t+n.duration)/raw.ppq-start)*beat*rate))};
 }).filter(n=>n.end>n.start);
 const registers=new Uint8Array(frames*14),sounding=[0,0,0],poly=[0,0,0],voiceEvents=[],last=[null,null,null];let noiseFrames=0;
 for(let f=0;f<frames;f++){
  const b=f*14;registers[b+7]=63;registers[b+13]=255;
  for(let c=0;c<3;c++){
   const active=notes.filter(n=>n.channel===c&&n.start<=f&&n.end>f).sort((a,b)=>a.pitch-b.pitch);
   if(active.length>1)poly[c]++;
   const n=c===0?active.at(-1):c===2?active[0]:active[Math.floor(f/2)%Math.max(1,active.length)];
   let note=null;
   if(n){
    sounding[c]++;const age=f-n.start,left=n.end-f,base=c===0?12:c===1?10:11;
    let volume=Math.round((base-Math.min(c===1?3:2,Math.floor(age/3)))*Math.sqrt(n.velocity/100));
    if(left<3)volume=Math.max(0,volume-(3-left)*3);if(f>=frames-2)volume=0;
    const period=Math.max(1,Math.min(4095,Math.round(clock/(16*440*2**((n.pitch-69)/12)))));
    registers[b+c*2]=period&255;registers[b+c*2+1]=period>>8;registers[b+8+c]=Math.max(0,Math.min(15,volume));registers[b+7]&=~(1<<c);note=n.pitch;
    // A very short noise accent shares the bass channel; never a fourth voice.
    const tickInBeat=f%(beat*rate),beatIndex=Math.floor(f/(beat*rate));
    if(c===2&&['jig','train','seed-parade'].includes(s.id)&&beatIndex%2===1&&tickInBeat<2){registers[b+6]=10;registers[b+7]|=4;registers[b+7]&=~32;registers[b+10]=7;noiseFrames++;note=null;}
   }
   if(note!==last[c]?.pitch){if(last[c]){last[c].duration=f/rate-last[c].start;voiceEvents.push(last[c]);}last[c]=note===null?null:{channel:c,pitch:note,start:f/rate,duration:0};}
  }
 }
 for(const n of last)if(n){n.duration=frames/rate-n.start;voiceEvents.push(n);}
 const bytes=ym(registers,raw.id,raw.model),decoded=readYM(bytes);if(decoded.frames!==frames||decoded.clock!==clock)throw Error('YM roundtrip failed');
 for(let i=0;i<registers.length;i++)if(decoded.registers[i]!==registers[i])throw Error('Register roundtrip failed');
 const rendered=renderYM(decoded);let sum=0,peak=0;for(const sample of rendered.pcm){sum+=(sample/32768)**2;peak=Math.max(peak,Math.abs(sample)/32768);}
 const rms=Math.sqrt(sum/rendered.pcm.length),gain=Math.min(8,.11/Math.max(rms,1e-8),.9/Math.max(peak,1e-8));
 if(rms<.005||notes.length<(Number(raw.round)>=3?8:25))throw Error(raw.id+' is silent or sparse');
 const wave=Array.from({length:256},(_,j)=>{let p=0;for(let i=Math.floor(j*rendered.pcm.length/256);i<Math.floor((j+1)*rendered.pcm.length/256);i++)p=Math.max(p,Math.abs(rendered.pcm[i])/32768*gain);return Math.round(p*1000)/1000;});
 await writeFile(resolve(dest,raw.id+'.ym'),bytes);await writeFile(resolve(dest,raw.id+'.wav'),wav(rendered.pcm,rendered.rate,gain));await writeFile(resolve(dest,raw.id+'-ay.mid'),midi(voiceEvents,s.bpm,frames/rate,s.meter));
 for(const suffix of (s.source==='ace-step'?['-raw.mid']:['-raw.mid','-primer.mid']))await copyFile(resolve(input,raw.id+suffix),resolve(dest,raw.id+suffix));
 const stats={sourceNotes:notes.length,voiceOccupancy:sounding.map(n=>Math.round(n/frames*100)),polyphonyReductionFrames:poly,noiseFrames,rms,peak,gain,frames,clock,registerRate:rate,generatedEvents:raw.generatedEvents};
 const record={id:raw.id,family:s.id,title:s.title,variant:raw.variant,brief:s.brief,tags:s.tags,bpm:s.bpm,meter:s.meter.join('/'),duration:rendered.pcm.length/rendered.rate,seed:raw.seed,temperature:raw.temperature,model:raw.model,modelRevision:raw.modelRevision,codeRevision:raw.codeRevision,promptSeconds:raw.promptTicks/raw.ppq*beat,promptIncluded:false,stats,waveform:wave,notes:voiceEvents,files:{audio:raw.id+'.wav',ym:raw.id+'.ym',midi:raw.id+'-ay.mid',raw:raw.id+'-raw.mid',primer:raw.id+'-primer.mid'},sha256:createHash('sha256').update(bytes).digest('hex')};
 record.source=s.source||'original-primers';record.sampler=raw.sampler||'upstream';
 if(s.source==='ace-step')delete record.files.primer;
 if(s.seedFile){record.seedFile=s.seedFile;record.seedSha256=s.seedSha256;record.files.seed=raw.id+'-seed.mid';await copyFile(resolve(input,raw.id+'-seed.mid'),resolve(dest,record.files.seed));}
 if(raw.reviewQC)record.reviewQC=raw.reviewQC;
 if(raw.originalAudio){record.files.original=raw.id+'-original.wav';await copyFile(resolve(input,raw.originalAudio),resolve(dest,record.files.original));}
 if(raw.transcription)record.transcription=raw.transcription;
 if(raw.cadenceEdits!==undefined)record.cadenceEdits=raw.cadenceEdits;
 for(const key of ['round','preferredRenderer','originalDuration','variantLabel','promptCaption','seedPromptFile','seedPromptSha256','adaptationStatus','arrangementKind'])if(raw[key]!==undefined)record[key]=raw[key];
 catalog.push(record);console.log(raw.id,record.duration.toFixed(1)+'s',notes.length+' model notes','voices',stats.voiceOccupancy,'gain',gain.toFixed(2));
}
const order=['ace-seed-wicket','ace-seed-ferry','ace-seed-abbey','ace-seed-parade','ace-seed-stair','seed-wicket','seed-ferry','seed-abbey','seed-parade','seed-stair','garden','chess','jig','queen','oldwall','train'];catalog.sort((a,b)=>order.indexOf(a.family)-order.indexOf(b.family)||a.variant.localeCompare(b.variant));
await writeFile(resolve(dest,'manifest.json'),JSON.stringify({format:'ai4ay-library',version:1,batch:'2026-12-01-skytnt-01',generatedAt:new Date().toISOString(),model:{name:'SkyTNT MIDI model tv2o-medium',url:'https://github.com/SkyTNT/midi-model',weights:'https://huggingface.co/skytnt/midi-model-tv2o-medium'},audio:{chip:'AY/YM',clock,registerRate:rate,channels:3},tracks:catalog},null,2));
await report(sourceFiles.length,sourceFiles.length);
