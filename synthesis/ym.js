// Port of the bundled ST-Sound YM2149 integer synthesis path (GPL-2.0-or-later).
// Copyright (C) 1995–1999 Arnaud Carre. See THIRD_PARTY.md.
import {unpackLha} from './lh5.js';
import {bytesToString} from './assets.js';
const volumes=[62,161,265,377,580,774,1155,1575,2260,3088,4570,6233,9330,13187,21220,32767].map(n=>Math.trunc(n/3));
const wave=[[1,0,0,0,0,0,0,0],[0,1,0,0,0,0,0,0],[1,0,1,0,1,0,1,0],[1,0,0,0,0,0,0,0],[1,0,0,1,1,0,0,1],[1,0,1,1,1,1,1,1],[0,1,0,1,0,1,0,1],[0,1,1,1,1,1,1,1],[0,1,1,0,0,1,1,0],[0,1,0,0,0,0,0,0]];
const envs=Array.from({length:16},(_,n)=>{const w=wave[n<4?0:n<8?1:n-6];return Uint8Array.from({length:64},(_,i)=>{const k=i>>4,a=w[k*2],b=w[k*2+1];return a*15+(b-a)*(i&15);});});
export class YMChip{
  constructor(clock=2000000,rate=44100){this.clock=clock;this.rate=rate;this.reg=new Uint8Array(14);this.pos=new Uint32Array(3);this.step=new Uint32Array(3);this.dc=new Int32Array(512);this.reset();}
  reset(){this.noisePos=0;this.envPos=0;this.envPhase=0;this.shape=0;this.dc.fill(0);this.dcPos=0;this.sum=0;this.lp0=0;this.lp1=0;for(let i=0;i<14;i++)this.write(i,0);this.write(7,255);this.noise=65535;this.rack=1;}
  write(i,data){
    this.reg[i]=data&(i===1||i===3||i===5||i===13?15:i===6||i>=8&&i<=10?31:255);
    if(i<=5){const v=i>>1,p=(this.reg[v*2+1]<<8)+this.reg[v*2];this.step[v]=p<=5?0:Math.trunc(this.clock*2**28/(p*this.rate));if(!this.step[v])this.pos[v]=0x80000000;}
    else if(i===6){const p=this.reg[6];this.noiseStep=p<3?0:Math.trunc(this.clock*4096/(p*this.rate));if(!this.noiseStep){this.noisePos=0;this.noise=65535;}}
    else if(i===11||i===12){const p=this.reg[11]+this.reg[12]*256;this.envStep=p<3?0:Math.trunc(this.clock*2**23/(p*this.rate))>>>0;}
    else if(i===13){this.envPos=0;this.envPhase=0;this.shape=data&15;}
  }
  sample(){
    if(this.noisePos&0xffff0000){const bit=(this.rack&1)^(this.rack>>2&1);this.rack=(this.rack>>1)|(bit<<16);this.noise^=bit?0:65535;this.noisePos&=65535;}
    const env=volumes[envs[this.shape][this.envPhase*32+(this.envPos>>>27)]],m=this.reg[7];let vol=0;
    for(let v=0;v<3;v++){const gate=((this.pos[v]>>31)|(m&(1<<v)?65535:0))&(this.noise|(m&(8<<v)?65535:0));vol+=(this.reg[8+v]&16?env:volumes[this.reg[8+v]&15])&gate;this.pos[v]+=this.step[v];}
    this.noisePos=(this.noisePos+this.noiseStep)>>>0;this.envPos=(this.envPos+this.envStep)>>>0;if(!this.envPhase&&this.envPos<this.envStep)this.envPhase=1;
    this.sum+=vol-this.dc[this.dcPos];this.dc[this.dcPos]=vol;this.dcPos=(this.dcPos+1)&511;
    const input=vol-Math.trunc(this.sum/512),out=(this.lp0>>2)+(this.lp1>>1)+(input>>2);this.lp0=this.lp1;this.lp1=input;return out<<16>>16;
  }
}
export function readYM(bytes){
  const data=unpackLha(bytes),v=new DataView(data.buffer,data.byteOffset,data.byteLength),type=bytesToString(data.subarray(0,4));let frames,clock=2000000,rate=50,loop=0,p=4,stride=14,title='',author='',comment='';
  if(type==='YM5!'||type==='YM6!'){
    if(bytesToString(data.subarray(4,12))!=='LeOnArD!')throw Error('Invalid YM signature');
    frames=v.getUint32(12);const drums=v.getUint16(20);clock=v.getUint32(22);rate=v.getUint16(26);loop=v.getUint32(28);p=34+v.getUint16(32);stride=16;
    if(drums)throw Error('YM digidrums not yet supported');
    function nt(){const end=data.indexOf(0,p);if(end<0)throw Error('Truncated YM metadata');const s=bytesToString(data.subarray(p,end));p=end+1;return s;}
    title=nt();author=nt();comment=nt();
  }else if(type==='YM3!'||type==='YM3b'){frames=Math.trunc((data.length-4)/14);if(type==='YM3b')loop=v.getUint32(data.length-4,true);}
  else throw Error(`YM format ${type} not yet supported`);
  if(frames<1||frames>200000||rate<1||rate>1000||p+frames*stride>data.length)throw Error('Invalid YM dimensions');
  // The bundled native YM5/6 loader forces interleaving, irrespective of the flag.
  const registers=new Uint8Array(frames*14);
  for(let f=0;f<frames;f++){if(stride===16&&((data[p+frames+f]|data[p+frames*3+f])&0x30))throw Error('YM special effects not yet supported');for(let i=0;i<14;i++)registers[f*14+i]=data[p+i*frames+f];}
  return {frames,clock,rate,loop,title,author,comment,registers};
}
export function renderYM(song){
  const rate=44100,size=Math.trunc(Math.trunc(song.frames*1000/song.rate)/100)*4410,pcm=new Int16Array(size),chip=new YMChip(song.clock,rate),perFrame=Math.trunc(rate/song.rate);
  let frame=0,at=0;
  while(at<size){const count=Math.min(perFrame,size-at);if(count===perFrame){const off=frame*14;for(let i=0;i<13;i++)chip.write(i,song.registers[off+i]);if(song.registers[off+13]!==255)chip.write(13,song.registers[off+13]);frame++;}
    for(let i=0;i<count;i++)pcm[at++]=chip.sample();
  }
  return {pcm,rate,loopFrame:song.loop,frameRate:song.rate};
}
