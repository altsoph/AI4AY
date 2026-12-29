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

const INSTRUMENTS={
 lead_flute:{env:[11,13,14,13,13,12,12],sustain:12,release:2,vibDelay:5,vibDepth:.16,vibSpeed:.70,detune:0},
 lead_bright:{env:[13,14,13,13,12,12],sustain:12,release:2,vibDelay:6,vibDepth:.18,vibSpeed:.74,detune:0},
 lead_pluck:{env:[14,13,12,12,11,11,10,10,9],sustain:9,release:1,vibDelay:8,vibDepth:.09,vibSpeed:.64,detune:0},
 lead_blip:{env:[15,14,13,13,12,12],sustain:12,release:2,vibDelay:6,vibDepth:.17,vibSpeed:.72,detune:0},
 lead_celesta:{env:[15,13,11,9,8,7,6,5,4,4],sustain:3,release:1,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0},
 lead_baritone_cello:{env:[9,12,14,14,13,13,12],sustain:12,release:2,vibDelay:5,vibDepth:.16,vibSpeed:.58,detune:0},
 lead_baritone_double:{env:[9,11,12,11,10,10,9],sustain:9,release:2,vibDelay:5,vibDepth:.14,vibSpeed:.56,detune:.12},
 lead_harpsichord:{env:[15,13,11,10,9,8,7,6,5],sustain:4,release:1,chiffNoise:6,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0},
 lead_bowed_swell:{env:[4,7,10,12,13,14,14,13],sustain:12,release:3,tremolo:[0,-1,-2,-1],vibDelay:4,vibDepth:.23,vibSpeed:.67,detune:0},
 lead_razor_synth:{env:[15,15,14,14,13,13],sustain:12,release:1,gateEnd:5,chiffNoise:4,vibDelay:5,vibDepth:.20,vibSpeed:.78,detune:0},
 lead_sync_saw:{useHwEnv:true,envShape:12,hwFrames:6,hwPriority:2,maxHwCents:18,tailEnv:[14,14,13,13,12],sustain:12,release:1,gateEnd:5,chiffNoise:4,vibDelay:5,vibDepth:.20,vibSpeed:.78,detune:0},
 lead_echo:{env:[9,8,8,7,7,6,6],sustain:6,release:1,vibDelay:7,vibDepth:.10,vibSpeed:.68,detune:0},
 lead_echo_crystal:{env:[10,8,7,6,5,4,3],sustain:2,release:1,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0},
 lead_detuned_double:{env:[10,11,11,10,10,9,9],sustain:9,release:2,vibDelay:5,vibDepth:.14,vibSpeed:.65,detune:.11},
 lead_chorus:{env:[12,13,13,12,12,11],sustain:11,release:2,vibDelay:4,vibDepth:.19,vibSpeed:.66,detune:.06},
 counter_lute:{env:[10,10,9,9,8,8,7,7],sustain:7,release:1,vibDelay:8,vibDepth:.07,vibSpeed:.63,detune:-.04},
 counter_harp:{env:[11,9,8,7,6,5,4,3],sustain:3,release:1,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0},
 counter_harpsichord:{env:[12,10,9,8,7,6,5,4],sustain:3,release:1,chiffNoise:5,vibDelay:99,vibDepth:0,vibSpeed:0,detune:-.03},
 counter_swell_pad:{env:[3,5,7,9,9,8,8],sustain:8,release:3,vibDelay:5,vibDepth:.14,vibSpeed:.62,detune:-.05},
 counter_flute:{env:[8,10,10,9,9,8,8],sustain:8,release:2,vibDelay:6,vibDepth:.13,vibSpeed:.68,detune:-.03},
 duet_third:{env:[7,8,9,8,8,7,7],sustain:7,release:2,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0},
 arp_gentle:{env:[9,8,8,7,7,6,6,5],sustain:5,release:1,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0},
 arp_harpsichord:{env:[11,10,9,9,8,8,7,7,6],sustain:6,release:1,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0},
 arp_shimmer:{env:[10,10,9,8,8,7,6,6,5],sustain:5,release:1,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0},
 bass_pizzicato:{env:[12,11,10,8,7,6,5],sustain:4,release:1,gateEnd:3,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0},
 bass_gentle_bounce:{env:[11,10,10,9,9,8,8],sustain:8,release:1,gateEnd:4,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0},
 bass_soft_walk:{env:[10,10,10,9,9,8,8],sustain:8,release:1,vibDelay:12,vibDepth:.05,vibSpeed:.52,detune:0},
 bass_pedal:{env:[9,10,10,10,9,9,9],sustain:9,release:2,vibDelay:10,vibDepth:.05,vibSpeed:.48,detune:0},
 bass_bouncy:{env:[13,13,12,12,11,11,10,10,9],sustain:9,release:1,gateEnd:5,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0},
 bass_warm:{env:[12,12,12,11,11,10,10,9],sustain:9,release:1,vibDelay:10,vibDepth:.06,vibSpeed:.55,detune:0},
 bass_hw_saw:{useHwEnv:true,envShape:12,hwFrames:7,hwPriority:10,tailEnv:[9,8,8,7,7,6],sustain:6,release:1,gateEnd:4,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0},
 bass_env:{useHwEnv:true,envShape:12,hwPriority:10,vibDelay:99,vibDepth:0,vibSpeed:0,detune:0}
};

const pitchToFreq=p=>440*2**((p-69)/12);
const pitchToPeriod=p=>Math.max(1,Math.min(4095,Math.round(clock/(16*pitchToFreq(p)))));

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

function ym(registers,title,model,loopFrame=0,frameRate=rate){
 const ymRate=Math.max(25,Math.min(200,Math.round(frameRate)));
 const count=registers.length/14,h=Buffer.alloc(34);h.write('YM6!LeOnArD!');h.writeUInt32BE(count,12);h.writeUInt32BE(1,16);h.writeUInt32BE(clock,22);h.writeUInt16BE(ymRate,26);h.writeUInt32BE(loopFrame,28);
 const strings=Buffer.from(title+'\0'+model+`; AI4AY arrangement\0Three PSG channels, no samples, ${Number(frameRate).toFixed(2).replace(/\.00$/,'')} Hz\0`,'ascii'),data=Buffer.alloc(count*16);
 for(let c=0;c<16;c++)for(let f=0;f<count;f++)data[c*count+f]=c<14?registers[f*14+c]:0;
 return Buffer.concat([h,strings,data,Buffer.from('End!')]);
}

function wav(pcm,rate,gain){const b=Buffer.alloc(44+pcm.length*2);b.write('RIFF');b.writeUInt32LE(b.length-8,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);b.writeUInt16LE(1,20);b.writeUInt16LE(1,22);b.writeUInt32LE(rate,24);b.writeUInt32LE(rate*2,28);b.writeUInt16LE(2,32);b.writeUInt16LE(16,34);b.write('data',36);b.writeUInt32LE(pcm.length*2,40);for(let i=0;i<pcm.length;i++)b.writeInt16LE(Math.max(-32768,Math.min(32767,Math.round(pcm[i]*gain))),44+i*2);return b;}

function drumOverride(kind,age){
 if(kind==='kick')return age===0?{tone:46,noise:24,vol:14}:{tone:35,noise:null,vol:12};
 if(kind==='chip_kick')return age===0?{tone:52,noise:18,vol:13}:age===1?{tone:39,noise:null,vol:12}:{tone:30,noise:null,vol:10};
 if(kind==='chip_snare')return age===0?{tone:62,noise:8,vol:11}:{tone:null,noise:13,vol:8};
 if(kind==='chip_tom')return age===0?{tone:57,noise:null,vol:11}:age===1?{tone:52,noise:null,vol:10}:{tone:47,noise:null,vol:9};
 if(kind==='tabor')return age===0?{tone:49,noise:19,vol:12}:{tone:43,noise:null,vol:10};
 if(kind==='soft_tabor')return age===0?{tone:48,noise:21,vol:9}:{tone:43,noise:null,vol:7};
 if(kind==='snare')return age===0?{tone:58,noise:11,vol:11}:{tone:null,noise:15,vol:8};
 if(kind==='hat')return {tone:null,noise:3,vol:6};
 if(kind==='soft_brush')return {tone:null,noise:4,vol:4};
 return null;
}

const catalog=[];
const sourceFiles=(await readdir(input)).filter(f=>f.endsWith('.json')).sort();let processed=0;await report(0,sourceFiles.length);
for(const file of sourceFiles){
 await report(processed++,sourceFiles.length,file.replace(/\.json$/,''));
 const raw=JSON.parse(await readFile(resolve(input,file),'utf8'));
 if(Number(raw.round)>=4&&!raw.reviewQC?.pass&&process.env.MUSIC_PUBLISH_FAILED!=='1'){console.log('Retained unpublished QC failure:',raw.id);continue;}
 const s=raw.style,trackRate=Number(raw.frameRate||s.frameRate||rate),exactBpm=s.exactBpm||s.bpm,beat=60/exactBpm,bar=s.meter[0]*4/s.meter[1],start=raw.promptTicks/raw.ppq;
 const available=Math.max(raw.durationBeats||0,Math.max(...raw.notes.map(n=>(n.t+n.duration)/raw.ppq))-start);
 const targetBars=s.targetBars||(s.source==='Music/Seeds'?16:Math.round(48/(beat*bar)));
 const bars=Math.min(Math.floor((available+1e-6)/bar),targetBars),seconds=bars*bar*beat,frames=Math.round(seconds*trackRate);
 if(seconds<8)throw Error(raw.id+' generated too short a continuation: '+seconds);
 const trackerMode=Boolean(raw.trackerEngine);
 const loopBeat=raw.loopBeat!==undefined?Math.max(0,raw.loopBeat-start):0;
 const loopFrame=raw.seamlessLoop||loopBeat>0?Math.max(0,Math.min(frames-1,Math.round(loopBeat*beat*trackRate))):0;
 const seamless=Boolean(raw.seamlessLoop||loopFrame>0);

 const notes=raw.notes.filter(n=>n.t/raw.ppq>=start&&n.t/raw.ppq<start+bars*bar&&n.channel<3).map((n,id)=>{
  let pitch=n.pitch;while(pitch<28)pitch+=12;while(pitch>96)pitch-=12;
  if(!trackerMode){while(pitch<36)pitch+=12;while(pitch>95)pitch-=12;}
  return {...n,id,pitch,start:Math.round((n.t/raw.ppq-start)*beat*trackRate),end:Math.min(frames,Math.round(((n.t+n.duration)/raw.ppq-start)*beat*trackRate))};
 }).filter(n=>n.end>n.start);

 // Optional 1-2 frame multiplexed drum hits (never a 4th channel)
 const drumFrames=new Map();
 if(Array.isArray(raw.drums)){
  for(const d of raw.drums){
   const beatPos=d.t/raw.ppq-start;
   if(beatPos<0||beatPos>=bars*bar)continue;
   const f0=Math.round(beatPos*beat*trackRate),len=d.kind==='hat'?1:(d.kind==='chip_kick'||d.kind==='chip_tom'?3:2);
   const targetCh=d.channel!==undefined?d.channel:(d.kind==='hat'?1:2);
   for(let k=0;k<len&&f0+k<frames;k++){
    const key=`${f0+k}:${targetCh}`;
    if(!drumFrames.has(key)||['kick','snare','chip_kick','chip_snare','chip_tom'].includes(d.kind))drumFrames.set(key,{kind:d.kind,age:k});
   }
  }
 }

 const registers=new Uint8Array(frames*14),sounding=[0,0,0],poly=[0,0,0],voiceEvents=[],last=[null,null,null];
 let noiseFrames=0,arpActiveFrames=0,vibActiveFrames=0,envActiveFrames=0,activeEnvShape=-1,activeEnvOwner=-1;

 for(let f=0;f<frames;f++){
  const b=f*14;registers[b+7]=63;registers[b+13]=255;
  let frameHwEnvUsed=false;
  // Arbitrate single R13 hardware envelope across channels by hwPriority so bass_hw_saw keeps priority over lead_sync_saw
  let hwOwnerChannel=-1,bestHwPrio=-1;
  if(trackerMode){
   for(let c=0;c<3;c++){
    if(drumFrames.has(`${f}:${c}`))continue;
    const activeC=notes.filter(n=>n.channel===c&&n.start<=f&&n.end>f).sort((a,b)=>a.pitch-b.pitch);
    const nc=c===0?activeC.at(-1):c===2?activeC[0]:activeC[Math.floor(f/2)%Math.max(1,activeC.length)];
    if(!nc)continue;
    const defI=c===0?'lead_bright':c===1?(Array.isArray(nc.arp)&&nc.arp.length>1?'arp_harpsichord':'counter_lute'):'bass_bouncy';
    const instC=INSTRUMENTS[nc.inst]||INSTRUMENTS[defI];
    const ageC=f-nc.start;
    if(instC.useHwEnv&&(instC.hwFrames===undefined||ageC<instC.hwFrames)){
     const prio=instC.hwPriority??5;
     if(prio>bestHwPrio){bestHwPrio=prio;hwOwnerChannel=c;}
    }
   }
  }
  for(let c=0;c<3;c++){
   const active=notes.filter(n=>n.channel===c&&n.start<=f&&n.end>f).sort((a,b)=>a.pitch-b.pitch);
   if(active.length>1)poly[c]++;
   const n=c===0?active.at(-1):c===2?active[0]:active[Math.floor(f/2)%Math.max(1,active.length)];
   let displayNote=null;

   const drum=drumFrames.get(`${f}:${c}`);
   if(trackerMode&&drum){
    const hit=drumOverride(drum.kind,drum.age);
    if(hit){
     sounding[c]++;
     if(hit.tone!==null){
      const p=pitchToPeriod(hit.tone);
      registers[b+c*2]=p&255;registers[b+c*2+1]=p>>8;registers[b+7]&=~(1<<c);
     }
     if(hit.noise!==null){
      registers[b+6]=hit.noise&31;registers[b+7]&=~(8<<c);noiseFrames++;
     }
     registers[b+8+c]=Math.max(0,Math.min(15,hit.vol));
     displayNote=n?n.pitch:null;
    }
   }else if(n){
    sounding[c]++;
    const age=f-n.start,left=n.end-f;
    if(!trackerMode){
     const base=c===0?12:c===1?10:11;
     let volume=Math.round((base-Math.min(c===1?3:2,Math.floor(age/3)))*Math.sqrt(n.velocity/100));
     if(left<3)volume=Math.max(0,volume-(3-left)*3);if(!seamless&&f>=frames-2)volume=0;
     const period=pitchToPeriod(n.pitch);
     registers[b+c*2]=period&255;registers[b+c*2+1]=period>>8;registers[b+8+c]=Math.max(0,Math.min(15,volume));registers[b+7]&=~(1<<c);displayNote=n.pitch;
     const tickInBeat=f%(beat*trackRate),beatIndex=Math.floor(f/(beat*trackRate));
     if(c===2&&['jig','train','seed-parade'].includes(s.id)&&beatIndex%2===1&&tickInBeat<2){registers[b+6]=10;registers[b+7]|=4;registers[b+7]&=~32;registers[b+10]=7;noiseFrames++;displayNote=null;}
    }else{
     const defaultInst=c===0?'lead_bright':c===1?(Array.isArray(n.arp)&&n.arp.length>1?'arp_harpsichord':'counter_lute'):'bass_bouncy';
     const inst=INSTRUMENTS[n.inst]||INSTRUMENTS[defaultInst];
     let exactPitch=n.pitch+(inst.detune||0);
     if(Array.isArray(n.ornament)&&age<n.ornament.length){
      exactPitch+=n.ornament[age];
     }else if(Array.isArray(n.arp)&&n.arp.length>1){
      exactPitch+=n.arp[age%n.arp.length];
      arpActiveFrames++;
     }else{
      if(n.slideFrom!==undefined&&age<(n.slideFrames||3)){
       const ratio=age/(n.slideFrames||3);
       exactPitch=n.slideFrom+(n.pitch-n.slideFrom)*ratio;
      }
      const vd=n.vibDelay??inst.vibDelay,vdep=n.vibDepth??inst.vibDepth,vspd=n.vibSpeed??inst.vibSpeed;
      if(vdep>0&&age>=vd&&n.end-n.start>=vd+3){
       exactPitch+=Math.sin((age-vd)*vspd)*vdep;
       vibActiveFrames++;
      }
     }
     const rawHwCand=inst.useHwEnv&&c===hwOwnerChannel&&!frameHwEnvUsed&&(inst.hwFrames===undefined||age<inst.hwFrames);
     const shape=n.envShape||inst.envShape||12;
     const freq=pitchToFreq(exactPitch);
     const envDiv=(shape===10||shape===14)?512:256;
     const envPeriod=Math.max(2,Math.min(65535,Math.round(clock/(envDiv*freq))));
     const hwCentsErr=1200*Math.abs(Math.log2((clock/(envDiv*envPeriod))/freq));
     const useHwNow=rawHwCand&&hwCentsErr<=(inst.maxHwCents??22);
     if(useHwNow){
      frameHwEnvUsed=true;envActiveFrames++;
      // Phase-lock tone generator to exact integer multiple of hardware envelope period to eliminate tuning drift
      const toneMult=(shape===10||shape===14)?32:16;
      const tonePeriod=Math.max(1,Math.min(4095,envPeriod*(toneMult/2)));
      registers[b+11]=envPeriod&255;registers[b+12]=(envPeriod>>8)&255;
      if(age===0||activeEnvShape!==shape||activeEnvOwner!==c){registers[b+13]=shape;activeEnvShape=shape;activeEnvOwner=c;}
      registers[b+c*2]=tonePeriod&255;registers[b+c*2+1]=tonePeriod>>8;
      registers[b+8+c]=16;
      registers[b+7]&=~(1<<c);
      displayNote=n.pitch;
     }else{
      const displacedHw=inst.useHwEnv&&(inst.hwFrames===undefined||age<inst.hwFrames);
      const envArr=inst.useHwEnv?(displacedHw?[14,13,13,12,12,11]:(inst.tailEnv||[8,7,6])):(inst.env||[12]);
      const envAge=inst.useHwEnv?(displacedHw?age:Math.max(0,age-(inst.hwFrames||0))):age;
      let volume=envAge<envArr.length?envArr[envAge]:(inst.sustain??9);
      if(Array.isArray(inst.tremolo)&&envAge>=envArr.length){
       volume+=inst.tremolo[(envAge-envArr.length)%inst.tremolo.length];
      }
      const velScale=Math.max(.38,Math.min(1.16,Math.sqrt((n.velocity||85)/88)));
      volume=Math.round(volume*velScale);
      if(inst.gateEnd!==undefined&&left===1&&n.end-n.start>=4)volume=Math.min(volume,inst.gateEnd);
      else if(left<=inst.release&&n.end-n.start>=5)volume=Math.max(2,volume-(inst.release-left+1)*2);
      if(!seamless&&f>=frames-2)volume=0;
      const period=pitchToPeriod(exactPitch);
      registers[b+c*2]=period&255;registers[b+c*2+1]=period>>8;
      registers[b+8+c]=Math.max(0,Math.min(15,volume));
      if(volume>0){
       registers[b+7]&=~(1<<c);
       if(age===0&&inst.chiffNoise!==undefined&&(registers[b+7]&0x38)===0x38){
        registers[b+6]=inst.chiffNoise&31;
        registers[b+7]&=~(8<<c);
        noiseFrames++;
       }
      }
      displayNote=n.pitch;
     }
    }
   }
   if(displayNote!==last[c]?.pitch||(n&&last[c]&&n.id!==last[c].noteId)){
    if(last[c]){last[c].duration=f/trackRate-last[c].start;delete last[c].noteId;voiceEvents.push(last[c]);}
    last[c]=displayNote===null?null:{channel:c,pitch:displayNote,start:f/trackRate,duration:0,noteId:n?.id};
   }
  }
  if(!frameHwEnvUsed){activeEnvShape=-1;activeEnvOwner=-1;}
 }
 for(const n of last)if(n){n.duration=frames/trackRate-n.start;delete n.noteId;voiceEvents.push(n);}

 const bytes=ym(registers,raw.id,raw.model,loopFrame,trackRate),decoded=readYM(bytes);
 if(decoded.frames!==frames||decoded.clock!==clock||decoded.loop!==loopFrame)throw Error('YM roundtrip failed');
 for(let i=0;i<registers.length;i++)if(decoded.registers[i]!==registers[i])throw Error('Register roundtrip failed');
 const rendered=renderYM({...decoded,rate:trackRate});let sum=0,peak=0;for(const sample of rendered.pcm){sum+=(sample/32768)**2;peak=Math.max(peak,Math.abs(sample)/32768);}
 const rms=Math.sqrt(sum/rendered.pcm.length),gain=Math.min(8,.11/Math.max(rms,1e-8),.9/Math.max(peak,1e-8));
 if(rms<.005||notes.length<(Number(raw.round)>=3?8:25))throw Error(raw.id+' is silent or sparse');
 const wave=Array.from({length:256},(_,j)=>{let p=0;for(let i=Math.floor(j*rendered.pcm.length/256);i<Math.floor((j+1)*rendered.pcm.length/256);i++)p=Math.max(p,Math.abs(rendered.pcm[i])/32768*gain);return Math.round(p*1000)/1000;});
 await writeFile(resolve(dest,raw.id+'.ym'),bytes);await writeFile(resolve(dest,raw.id+'.wav'),wav(rendered.pcm,rendered.rate,gain));await writeFile(resolve(dest,raw.id+'-ay.mid'),midi(voiceEvents,exactBpm,frames/trackRate,s.meter));
 if(raw.cues)await writeFile(resolve(dest,raw.id+'-cues.json'),JSON.stringify(raw.cues,null,2));
 const copySuffixes=s.source==='ace-step'?['-raw.mid']:['-raw.mid','-primer.mid'];
 for(const suffix of copySuffixes){
  try{await copyFile(resolve(input,raw.id+suffix),resolve(dest,raw.id+suffix));}catch(e){if(suffix==='-raw.mid')throw e;}
 }
 const stats={sourceNotes:notes.length,voiceOccupancy:sounding.map(n=>Math.round(n/frames*100)),polyphonyReductionFrames:poly,noiseFrames,arpFrames:arpActiveFrames,vibratoFrames:vibActiveFrames,hwEnvelopeFrames:envActiveFrames,loopFrame,rms,peak,gain,frames,clock,registerRate:Number(trackRate.toFixed(4)),generatedEvents:raw.generatedEvents};
 const record={id:raw.id,family:s.id,title:s.title,variant:raw.variant,brief:s.brief,tags:s.tags,bpm:s.bpm,meter:s.meter.join('/'),duration:Number((frames/trackRate).toFixed(3)),loopFrame,loopStart:Number((loopFrame/trackRate).toFixed(3)),seamlessLoop:seamless,seed:raw.seed,temperature:raw.temperature,model:raw.model,modelRevision:raw.modelRevision,codeRevision:raw.codeRevision,promptSeconds:raw.promptTicks/raw.ppq*beat,promptIncluded:false,stats,waveform:wave,notes:voiceEvents,files:{audio:raw.id+'.wav',ym:raw.id+'.ym',midi:raw.id+'-ay.mid',raw:raw.id+'-raw.mid',primer:raw.id+'-primer.mid'},sha256:createHash('sha256').update(bytes).digest('hex')};
 if(raw.cues){record.files.cues=raw.id+'-cues.json';record.frameRate=Number(trackRate.toFixed(4));}
 if(raw.blockProfiles)record.blockProfiles=raw.blockProfiles;
 record.source=s.source||'original-primers';record.sampler=raw.sampler||'upstream';
 if(s.source==='ace-step')delete record.files.primer;
 if(s.seedFile){record.seedFile=s.seedFile;record.seedSha256=s.seedSha256;record.files.seed=raw.id+'-seed.mid';await copyFile(resolve(input,raw.id+'-seed.mid'),resolve(dest,record.files.seed));}
 if(raw.reviewQC)record.reviewQC=raw.reviewQC;
 if(raw.originalAudio){record.files.original=raw.id+'-original.wav';await copyFile(resolve(input,raw.originalAudio),resolve(dest,record.files.original));}
 if(raw.transcription)record.transcription=raw.transcription;
 if(raw.cadenceEdits!==undefined)record.cadenceEdits=raw.cadenceEdits;
 for(const key of ['round','preferredRenderer','originalDuration','variantLabel','promptCaption','seedPromptFile','seedPromptSha256','adaptationStatus','arrangementKind','trackerEngine','formSummary','lineage','featureMode','instrumentProfile','seedArchetype'])if(raw[key]!==undefined)record[key]=raw[key];
 catalog.push(record);console.log(raw.id,record.duration.toFixed(1)+'s',loopFrame?`(loop@${record.loopStart}s)`:'','notes='+notes.length,'voices='+stats.voiceOccupancy.join('/'),'arp='+arpActiveFrames,'vib='+vibActiveFrames,'noise='+noiseFrames);
}
const order=['ace-seed-wicket','ace-seed-ferry','ace-seed-abbey','ace-seed-parade','ace-seed-stair','seed-wicket','seed-ferry','seed-abbey','seed-parade','seed-stair','garden','chess','jig','queen','oldwall','train'];
catalog.sort((a,b)=>{const ia=order.indexOf(a.family),ib=order.indexOf(b.family);if(ia!==ib){if(ia<0)return 1;if(ib<0)return -1;return ia-ib;}return a.id.localeCompare(b.id);});
await writeFile(resolve(dest,'manifest.json'),JSON.stringify({format:'ai4ay-library',version:1,batch:'2026-12-01-skytnt-01',generatedAt:new Date().toISOString(),model:{name:'SkyTNT MIDI model tv2o-medium',url:'https://github.com/SkyTNT/midi-model',weights:'https://huggingface.co/skytnt/midi-model-tv2o-medium'},audio:{chip:'AY/YM',clock,registerRate:rate,channels:3},tracks:catalog},null,2));
await report(sourceFiles.length,sourceFiles.length);
