"""Fetch only the headless ACE DiT/VAE/text encoder, with pinned provenance."""
import hashlib
import json
from pathlib import Path
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from huggingface_hub import HfApi

ROOT=Path(__file__).resolve().parents[2]
DEST=ROOT/'data/ace/checkpoints'
REPO='ACE-Music/Ace-Step1.5'
REVISION='19671f406d603126926c1b7e2adc169acbcade22'

def download(entry):
    path=DEST/entry.rfilename;path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and path.stat().st_size==entry.size:return
    temp=path.with_suffix(path.suffix+'.part')
    print('Downloading',entry.rfilename,entry.size,flush=True)
    req=urllib.request.Request(f'https://huggingface.co/{REPO}/resolve/{REVISION}/{entry.rfilename}?download=true')
    digest=hashlib.sha256()
    with urllib.request.urlopen(req,timeout=120) as response,temp.open('wb') as out:
        while chunk:=response.read(4*1024*1024):out.write(chunk);digest.update(chunk)
    assert temp.stat().st_size==entry.size,entry.rfilename
    if entry.lfs:assert digest.hexdigest()==entry.lfs.sha256,entry.rfilename
    temp.replace(path);print('Saved',entry.rfilename,flush=True)

if __name__=='__main__':
    info=HfApi().model_info(REPO,revision=REVISION,files_metadata=True)
    files=[f for f in info.siblings if f.rfilename.startswith(('vae/','Qwen3-Embedding-0.6B/','acestep-v15-turbo/'))]
    with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(download,files))
    (DEST.parent/'model-provenance.json').write_text(json.dumps({'repo':REPO,'revision':REVISION,'files':[{'name':f.rfilename,'bytes':f.size,'sha256':f.lfs.sha256 if f.lfs else None} for f in files]},indent=2),encoding='utf-8')
