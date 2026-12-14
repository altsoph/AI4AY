// Offline AY-3-8910 render through the JavaScript port linked by true-grue/ayumi.
// The game player is unchanged. No WebAssembly, samples, or external audio service.
import {readFile,writeFile} from 'node:fs/promises';
import {report} from './progress.mjs';
import {resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {execFileSync} from 'node:child_process';
import {readYM} from '../../synthesis/ym.js';
const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..'),lab=resolve(root,'data'),dest=resolve(process.env.MUSIC_BUILD_DEST||resolve(lab,'public'));
const vendor=resolve(lab,'vendor/ayumi-js');
const revision=execFileSync('git',['-C',vendor,'rev-parse','HEAD'],{encoding:'utf8'}).trim();
if(revision!=='3a1fb9120cc2c5ef8f538af59b46701e4c2305bb')throw Error('Recheck changed Ayumi source');
let source=await readFile(resolve(vendor,'ayumi.js'),'utf8');
source=source.replace('Ayumi = function()','const Ayumi = function()')+'\nexport default Ayumi;\n';
const {default:Ayumi}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const manifest=JSON.parse(await readFile(resolve(dest,'manifest.json'),'utf8'));
function render(song,seconds){
 const rate=44100,ay=new Ayumi();ay.configure(false,song.clock,rate);for(let c=0;c<3;c++)ay.setPan(c,.5,false);
 const pcm=new Float32Array(Math.round(seconds*rate));let last=-1,sum=0,peak=0;
 for(let i=0;i<pcm.length;i++){
  const frame=Math.min(song.frames-1,Math.floor(i*song.rate/rate));
  if(frame!==last){last=frame;const r=song.registers.subarray(frame*14,frame*14+14);
   for(let c=0;c<3;c++){ay.setTone(c,r[c*2]+(r[c*2+1]<<8));ay.setMixer(c,r[7]>>c,r[7]>>(c+3),r[8+c]>>4);ay.setVolume(c,r[8+c]);}
   ay.setNoise(r[6]);ay.setEnvelope(r[11]+(r[12]<<8));if(r[13]!==255)ay.setEnvelopeShape(r[13]);
  }
  ay.process();ay.removeDC();const x=(ay.left+ay.right)*.5;if(!Number.isFinite(x))throw Error('Nonfinite AY output');pcm[i]=x;sum+=x*x;peak=Math.max(peak,Math.abs(x));
 }
 const rms=Math.sqrt(sum/pcm.length),gain=Math.min(8,.11/Math.max(rms,1e-8),.9/Math.max(peak,1e-8));
 const b=Buffer.alloc(44+pcm.length*2);b.write('RIFF');b.writeUInt32LE(b.length-8,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);b.writeUInt16LE(1,20);b.writeUInt16LE(1,22);b.writeUInt32LE(rate,24);b.writeUInt32LE(rate*2,28);b.writeUInt16LE(2,32);b.writeUInt16LE(16,34);b.write('data',36);b.writeUInt32LE(pcm.length*2,40);
 for(let i=0;i<pcm.length;i++)b.writeInt16LE(Math.max(-32768,Math.min(32767,Math.round(pcm[i]*gain*32767))),44+i*2);
 return {bytes:b,stats:{renderer:'ayumi-js',chip:'AY-3-8910',revision,rms:rms*gain,peak:peak*gain,gain}};
}
let processed=0;await report(0,manifest.tracks.length);
for(const track of manifest.tracks){
 await report(processed,manifest.tracks.length,track.title);
 const song=readYM(await readFile(resolve(dest,track.files.ym))),result=render(song,track.duration);
 track.files.ayumi=track.id+'-ayumi.wav';track.ayumi=result.stats;
 await writeFile(resolve(dest,track.files.ayumi),result.bytes);
 if(['revision-02','ace-step','skytnt','dizzy-heritage'].includes(track.source)){
  const solo={...song,registers:Uint8Array.from(song.registers)};
  for(let f=0;f<song.frames;f++){solo.registers[f*14+9]=0;solo.registers[f*14+10]=0;solo.registers[f*14+7]|=54;solo.registers[f*14+13]=255;}
  track.files.lead=track.id+'-lead.wav';await writeFile(resolve(dest,track.files.lead),render(solo,track.duration).bytes);
 }
 console.log(track.id,'AYumi',track.duration+'s','RMS',result.stats.rms.toFixed(3));
 await report(++processed,manifest.tracks.length);
}
manifest.audio.defaultRenderer='ayumi';manifest.audio.ayumiRevision=revision;
await writeFile(resolve(dest,'manifest.json'),JSON.stringify(manifest,null,2));
