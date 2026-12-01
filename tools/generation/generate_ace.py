"""Small local ACE-Step pilot. Save original audio before any MIDI transcription."""
import json
import os
from pathlib import Path
import sys
import time
import argparse
import hashlib
import re
from progress import report
sys.stdout.reconfigure(encoding='utf-8');sys.stderr.reconfigure(encoding='utf-8')

ROOT=Path(__file__).resolve().parents[2];RUNTIME=ROOT/'data';LAB=Path(os.environ.get('AI4AY_DATA',os.environ.get('MUSIC_LAB_DIR',str(RUNTIME))));VENDOR=RUNTIME/'vendor/ACE-Step-1.5'
os.environ.update(USE_TF='0',USE_FLAX='0',HF_HUB_OFFLINE='1',TOKENIZERS_PARALLELISM='false',ACESTEP_CHECKPOINTS_DIR=str(RUNTIME/'ace/checkpoints'),PYTHONUTF8='1')
sys.path.insert(0,str(VENDOR))
import torch
from acestep.handler import AceStepHandler
from acestep.inference import GenerationParams,GenerationConfig,generate_music

PROMPTS=[
 dict(id='ace-ferry',title='Переправа · ACE',bpm=96,key='G Major',root=67,scale=[0,2,4,5,7,9,11],meter=[4,4],caption='Unaccompanied solo wooden recorder playing a cheerful Georgian English hornpipe. One clear monophonic melody only, no chords, no bass, no drums, no other instruments. Dry close recording. Memorable question and answer phrases, a contrasting middle phrase, steady 4/4 pulse at 96 BPM in G major. Nimble, playful, whimsical British puzzle adventure. Eight bar dance tune with a clear cadence. Instrumental, no voices, no reverb.'),
 dict(id='ace-garden',title='Сад · ACE',bpm=120,key='C Major',root=60,scale=[0,2,4,5,7,9,11],meter=[4,4],caption='Solo unaccompanied flute, a bright whimsical English country dance for a fairy tale puzzle adventure. A single clearly articulated melody, one note at a time. No chords, no accompaniment, no percussion, no singing. Dry sound. C major, steady 120 BPM, 4/4. Catchy opening motif, playful answer, contrasting second phrase, return to a clear cadence. Light and lively, not mournful. Eight bars, start directly with the tune.'),
]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--config',type=Path);args=parser.parse_args()
    settings=json.loads(args.config.read_text(encoding='utf8')) if args.config else {}
    prompts=settings.get('prompts',PROMPTS);round_id=settings.get('round','02')
    total=sum(len(p.get('captions',[None,None])) for p in prompts);completed=0
    report(activity='Загрузка модели')
    if not re.fullmatch(r'\d{2,6}',round_id):raise ValueError('Two-digit round required')
    if int(round_id)>=3:
        for prompt in prompts:
            if prompt.get('seedPromptFile'):
                source=RUNTIME/'seeds'/prompt['seedPromptFile']
                if source.exists():prompt['seedPromptSha256']=hashlib.sha256(source.read_bytes()).hexdigest()
    torch.set_num_threads(4)
    handler=AceStepHandler()
    # Headless DiT-only mode deliberately does not download the unused 1.7B LM.
    # The upstream presence check includes that optional model; check each of the
    # three actual inference components here and leave model loading untouched.
    def present(**kwargs):
        base=kwargs['checkpoint_path']
        for folder in ['acestep-v15-turbo','vae','Qwen3-Embedding-0.6B']:
            if not any((base/folder).glob('*.safetensors')):raise FileNotFoundError(folder)
        return None
    handler._ensure_models_present=present
    message,ok=handler.initialize_service(project_root=str(RUNTIME/'ace'),config_path='acestep-v15-turbo',device='cuda',use_flash_attention=False,compile_model=False,offload_to_cpu=False,quantization=None,use_mlx_dit=False)
    print(message,flush=True)
    if not ok:raise RuntimeError('ACE initialization failed')
    report(0,total)
    out=LAB/('revision-'+round_id)/'ace-audio';out.mkdir(parents=True,exist_ok=True)
    snapshot=out.parent/'review-source.json'
    if not snapshot.exists():snapshot.write_bytes((LAB/'feedback.json').read_bytes())
    for pi,base_prompt in enumerate(prompts):
        for v,caption in enumerate(base_prompt.get('captions',[base_prompt.get('caption')]*2)):
            prompt={k:value for k,value in base_prompt.items() if k!='captions'};prompt['caption']=caption
            ident=prompt['id']+'-'+str(v+1);record=out/(ident+'.json')
            if record.exists():
                completed+=1;report(completed,total);print('Keeping',ident,flush=True);continue
            seed=settings.get('seedBase',20263000)+pi*100+(0 if settings.get('pairedSeed') else v);started=time.time()
            params=GenerationParams(caption=caption,lyrics='[Instrumental]',instrumental=True,bpm=prompt['bpm'],keyscale=prompt.get('keyscale',prompt['key']),timesignature=str(prompt['meter'][0]),duration=settings.get('duration',30),inference_steps=8,seed=seed,shift=3.0,thinking=False,use_cot_metas=False,use_cot_caption=False,use_cot_language=False,fade_in_duration=0,fade_out_duration=0)
            config=GenerationConfig(batch_size=1,use_random_seed=False,seeds=[seed],audio_format='wav')
            print('Generating',ident,flush=True)
            report(completed,total,item=prompt['title'],activity='Генерация аудио')
            result=generate_music(handler,None,params,config,save_dir=str(out))
            if not result.success:raise RuntimeError(result.error)
            if not result.audios:raise RuntimeError('No generated audio')
            wav=Path(result.audios[0]['path']);target=out/(ident+'.wav')
            if wav!=target:target.write_bytes(wav.read_bytes())
            record.write_text(json.dumps(dict(id=ident,prompt=prompt,seed=seed,model='ACE-Step 1.5 turbo',modelRevision='19671f406d603126926c1b7e2adc169acbcade22',codeRevision='ca1e85fe9430179831e6bc6be790c332190a3866',steps=8,shift=3.0,thinking=False,audioFile=target.name,seconds=time.time()-started),ensure_ascii=False,indent=2),encoding='utf8')
            print('Saved',ident,flush=True)
            completed+=1;report(completed,total)

if __name__=='__main__':main()
