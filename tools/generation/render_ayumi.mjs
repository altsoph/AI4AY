// Offline AY-3-8910 render through the JavaScript port linked by true-grue/ayumi.
// Supports studio ACB / ABC equal-power stereo and mono WAV output. No WebAssembly, samples, or external audio service.
import {readFile,writeFile} from 'node:fs/promises';
import {report} from './progress.mjs';
import {resolve,dirname} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {execFileSync} from 'node:child_process';
import {readYM} from '../../synthesis/ym.js';

const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..'),lab=resolve(root,'data');
const vendor=resolve(lab,'vendor/ayumi-js');
const revision=execFileSync('git',['-C',vendor,'rev-parse','HEAD'],{encoding:'utf8'}).trim();
if(revision!=='3a1fb9120cc2c5ef8f538af59b46701e4c2305bb')throw Error('Recheck changed Ayumi source');
let source=await readFile(resolve(vendor,'ayumi.js'),'utf8');
source=source.replace('Ayumi = function()','const Ayumi = function()')+'\nexport default Ayumi;\n';
const {default:Ayumi}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));

export const STEREO_PANS={
 acb:[0.24,0.76,0.50],
 abc:[0.24,0.50,0.76],
 mono:[0.50,0.50,0.50]
};

export function isolateLeadSong(song){
 const solo={...song,registers:Uint8Array.from(song.registers)};
 let lastSeenShape=-1,soloActiveShape=-1;
 for(let f=0;f<song.frames;f++){
  const off=f*14,origShape=song.registers[off+13],chAUsesEnv=(solo.registers[off+8]&16)!==0;
  if(origShape!==255)lastSeenShape=origShape;
  solo.registers[off+9]=0;
  solo.registers[off+10]=0;
  solo.registers[off+7]|=54;
  if(chAUsesEnv){
   if(origShape!==255){
    solo.registers[off+13]=origShape;
    soloActiveShape=origShape;
   }else if(soloActiveShape<0&&lastSeenShape>=0){
    solo.registers[off+13]=lastSeenShape;
    soloActiveShape=lastSeenShape;
   }
  }else{
   solo.registers[off+13]=255;
   soloActiveShape=-1;
  }
 }
 return solo;
}

export function renderAyumiSong(song,seconds,stereoMode='acb'){
 const mode=STEREO_PANS[stereoMode]?stereoMode:'acb';
 const channels=mode==='mono'?1:2;
 const pans=STEREO_PANS[mode],eqp=mode!=='mono';
 const rate=44100,ay=new Ayumi();
 ay.configure(false,song.clock,rate);
 for(let c=0;c<3;c++)ay.setPan(c,pans[c],eqp);
 const frameCount=Math.max(1,Math.round((seconds||(song.frames/song.rate))*rate));
 const pcm=new Float32Array(frameCount*channels);
 const songRate=Number(song.exactRate||song.rate||50);
 let last=-1,sum=0,peak=0;
 for(let i=0;i<frameCount;i++){
  const frame=Math.min(song.frames-1,Math.floor(i*songRate/rate));
  if(frame!==last){
   last=frame;
   const r=song.registers.subarray(frame*14,frame*14+14);
   for(let c=0;c<3;c++){
    ay.setTone(c,r[c*2]+(r[c*2+1]<<8));
    ay.setMixer(c,r[7]>>c,r[7]>>(c+3),r[8+c]>>4);
    ay.setVolume(c,r[8+c]);
   }
   ay.setNoise(r[6]);
   ay.setEnvelope(r[11]+(r[12]<<8));
   if(r[13]!==255)ay.setEnvelopeShape(r[13]);
  }
  ay.process();ay.removeDC();
  const l=ay.left,rCh=ay.right;
  if(!Number.isFinite(l)||!Number.isFinite(rCh))throw Error('Nonfinite AY output');
  if(channels===1){
   const x=(l+rCh)*.5;
   pcm[i]=x;sum+=x*x;peak=Math.max(peak,Math.abs(x));
  }else{
   pcm[i*2]=l;pcm[i*2+1]=rCh;
   sum+=(l*l+rCh*rCh)*.5;
   peak=Math.max(peak,Math.abs(l),Math.abs(rCh));
  }
 }
 const rms=Math.sqrt(sum/frameCount),gain=Math.min(8,.11/Math.max(rms,1e-8),.9/Math.max(peak,1e-8));
 const dataBytes=pcm.length*2;
 const b=Buffer.alloc(44+dataBytes);
 b.write('RIFF');b.writeUInt32LE(b.length-8,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);
 b.writeUInt16LE(1,20);b.writeUInt16LE(channels,22);b.writeUInt32LE(rate,24);
 b.writeUInt32LE(rate*channels*2,28);b.writeUInt16LE(channels*2,32);b.writeUInt16LE(16,34);
 b.write('data',36);b.writeUInt32LE(dataBytes,40);
 for(let i=0;i<pcm.length;i++)b.writeInt16LE(Math.max(-32768,Math.min(32767,Math.round(pcm[i]*gain*32767))),44+i*2);
 return {bytes:b,stats:{renderer:'ayumi-js',chip:'AY-3-8910',stereoMode:mode,channels,revision,rms:rms*gain,peak:peak*gain,gain}};
}

async function runCli(){
 const args=process.argv.slice(2);
 const argVal=flag=>{const idx=args.indexOf(flag);return idx>=0&&idx+1<args.length?args[idx+1]:null;};
 const batchJson=argVal('--batch-json');
 if(batchJson){
  const items=JSON.parse(await readFile(resolve(batchJson),'utf8'));
  for(const item of items){
   const song=readYM(await readFile(resolve(item.ym)));
   if(item.frameRate)song.exactRate=Number(item.frameRate);
   const dur=item.duration||song.frames/(song.exactRate||song.rate);
   const res=renderAyumiSong(song,dur,item.stereoMode||'acb');
   await writeFile(resolve(item.out),res.bytes);
  }
  return;
 }
 const singleYm=argVal('--ym'),singleOut=argVal('--out');
 if(singleYm&&singleOut){
  const song=readYM(await readFile(resolve(singleYm)));
  const stereo=argVal('--stereo')||process.env.AI4AY_STEREO_MODE||'acb';
  const dur=argVal('--duration')?Number(argVal('--duration')):song.frames/song.rate;
  const res=renderAyumiSong(song,dur,stereo);
  await writeFile(resolve(singleOut),res.bytes);
  return;
 }
 const dest=resolve(process.env.MUSIC_BUILD_DEST||resolve(lab,'public'));
 const defaultStereo=process.env.AI4AY_STEREO_MODE||'acb';
 const manifest=JSON.parse(await readFile(resolve(dest,'manifest.json'),'utf8'));
 let processed=0;await report(0,manifest.tracks.length);
 for(const track of manifest.tracks){
  await report(processed,manifest.tracks.length,track.title);
  const song=readYM(await readFile(resolve(dest,track.files.ym)));
  if(track.frameRate)song.exactRate=Number(track.frameRate);
  const trackStereo=track.stereoMode||defaultStereo;
  const result=renderAyumiSong(song,track.duration,trackStereo);
  track.files.ayumi=track.id+'-ayumi.wav';track.ayumi=result.stats;
  await writeFile(resolve(dest,track.files.ayumi),result.bytes);
  if(['revision-02','ace-step','skytnt','dizzy-heritage'].includes(track.source)){
   const solo=isolateLeadSong(song);
   track.files.lead=track.id+'-lead.wav';
   await writeFile(resolve(dest,track.files.lead),renderAyumiSong(solo,track.duration,'mono').bytes);
  }
  console.log(track.id,'AYumi',result.stats.stereoMode.toUpperCase(),track.duration+'s','RMS',result.stats.rms.toFixed(3));
  await report(++processed,manifest.tracks.length);
 }
 manifest.audio.defaultRenderer='ayumi';manifest.audio.ayumiRevision=revision;manifest.audio.stereoMode=defaultStereo;
 await writeFile(resolve(dest,'manifest.json'),JSON.stringify(manifest,null,2));
}

if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 await runCli();
}
