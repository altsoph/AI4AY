"""Download the explicitly requested SkyTNT model at a pinned revision."""
import hashlib
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / 'data/model'
REPO = 'skytnt/midi-model-tv2o-medium'
REVISION = '0f8f265d4330f4e46527ac2313200254c5757f5f'
WEIGHTS_SHA256 = '82ac8b2217f8f66f79737e444fe60c686d3cbfee54b0c8ef717f701213bbbb83'

def sha256(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def main():
    DEST.mkdir(parents=True,exist_ok=True)
    for name in ['config.json','model.safetensors']:
        path=DEST/name
        if path.exists() and (name!='model.safetensors' or sha256(path)==WEIGHTS_SHA256):
            print('Already present:',name,flush=True);continue
        url=f'https://huggingface.co/{REPO}/resolve/{REVISION}/{name}?download=true'
        temp=path.with_suffix(path.suffix+'.part')
        with urllib.request.urlopen(url,timeout=120) as response,temp.open('wb') as out:
            done=0
            while chunk:=response.read(1024*1024):
                out.write(chunk);done+=len(chunk)
                if done%(50*1024*1024)==0:print(name,done//1024//1024,'MiB',flush=True)
        if name=='model.safetensors' and sha256(temp)!=WEIGHTS_SHA256:raise RuntimeError('Model checksum mismatch')
        temp.replace(path);print('Downloaded:',name,flush=True)
    (DEST/'provenance.json').write_text(json.dumps({'repository':REPO,'revision':REVISION,'weightsSha256':WEIGHTS_SHA256},indent=2),encoding='utf-8')

if __name__=='__main__':main()
