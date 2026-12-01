// LH5 decoder derived from ST-Sound's LzhLib.cpp (GPL-2.0-or-later).
// Original algorithm: Haruhiko Okumura (1991), Kerwin F. Medina (1996).
// ST-Sound adaptation: Arnaud Carre, 1995–1999. See THIRD_PARTY.md.
export function unpackLha(data){
  if(String.fromCharCode(...data.subarray(2,7))!=='-lh5-')return data;
  const v=new DataView(data.buffer,data.byteOffset,data.byteLength),size=v.getUint32(11,true),packed=v.getUint32(7,true),start=data[0]+2;
  if(data[20]!==0||size>64*1024*1024||start+packed>data.length)throw Error('Unsupported or invalid LHA header');
  let bit=0;const input=data.subarray(start,start+packed);
  function get(n){if(n>16||bit+n>input.length*8+16)throw Error('Truncated LH5 data');let x=0;while(n--){x=x*2+((input[bit>>>3]??0)>>(7-(bit&7))&1);bit++;}return x;}
  function table(lengths,single){
    if(single!==undefined)return ()=>single;
    const counts=new Uint16Array(17),next=new Uint32Array(17),codes=new Map();
    for(const n of lengths){if(n>16)throw Error('Invalid LH5 Huffman length');if(n)counts[n]++;}
    let code=0;for(let n=1;n<=16;n++){code=(code+counts[n-1])*2;next[n]=code;}
    for(let i=0;i<lengths.length;i++){const n=lengths[i];if(n)codes.set(n*65536+next[n]++,i);}
    return ()=>{let c=0;for(let n=1;n<=16;n++){c=c*2+get(1);const x=codes.get(n*65536+c);if(x!==undefined)return x;}throw Error('Invalid LH5 Huffman code');};
  }
  function pt(nn,nb,special){const n=get(nb);if(!n)return table([],get(nb));if(n>nn)throw Error('Invalid LH5 tree');const lens=new Uint8Array(nn);let i=0;while(i<n){let c=get(3);if(c===7)while(get(1))c++;lens[i++]=c;if(i===special)i+=get(2);}return table(lens);}
  function ct(decode){const n=get(9);if(!n)return table([],get(9));if(n>510)throw Error('Invalid LH5 symbols');const lens=new Uint8Array(510);let i=0;while(i<n){const c=decode();if(c<=2)i+=c===0?1:c===1?get(4)+3:get(9)+20;else lens[i++]=c-2;}if(i>510)throw Error('Invalid LH5 run');return table(lens);}
  const out=new Uint8Array(size),dict=new Uint8Array(8192);let at=0,r=0,remaining=0,decodeC,decodeP;
  function put(v){out[at++]=v;dict[r]=v;r=(r+1)&8191;}
  while(at<size){if(!remaining){remaining=get(16);if(!remaining)throw Error('Empty LH5 block');const t=pt(19,5,3);decodeC=ct(t);decodeP=pt(14,4,-1);}remaining--;const c=decodeC();if(c<256)put(c);else{let d=decodeP();if(d)d=(1<<(d-1))+get(d-1);let p=(r-d-1)&8191;for(let j=0;j<c-253&&at<size;j++){put(dict[p]);p=(p+1)&8191;}}}
  return out;
}
