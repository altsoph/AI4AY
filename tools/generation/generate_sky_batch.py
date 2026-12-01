"""Bounded local SkyTNT generation with musical MIDI primers and saved QC."""
import argparse,copy,hashlib,json,math,time
from pathlib import Path
from progress import report
import numpy as np
import torch
from generate import LAB,RUNTIME,MIDIModel,MIDIModelConfig,MIDI
from regenerate_filtered import sampler
from revision_arrange import shape_lead,harmony,quality

def make_primer(style):
    rhythm={4:[.5,.5,1,.5,.5,1],3:[.5,.5,1,1],6:[.5]*6,2:[.5]*4}[style['meter'][0]]
    bar=style['meter'][0]*4/style['meter'][1];ppq=480
    track=[['set_tempo',0,int(60e6/style['bpm'])],['time_signature',0,style['meter'][0],int(math.log2(style['meter'][1])),24,8],['patch_change',0,0,74]]
    for b,phrase in enumerate(style['phrases']):
        t=b*bar
        for degree,duration in zip(phrase,rhythm):
            pitch=style['root']+style['scale'][degree%7]+12*(degree//7)
            track.append(['note',round(t*ppq),round(duration*.9*ppq),0,pitch,85]);t+=duration
    return [ppq,track],4*bar

def imported_primer(path,style):
    original=MIDI.midi2score(path.read_bytes());ppq=original[0]
    if not 1<=ppq<32768:raise ValueError('MIDI must use a musical PPQ timebase')
    lanes={}
    for ti,track in enumerate(original[1:]):
        for event in track:
            if event[0]=='note' and event[3]!=9:lanes.setdefault((ti,event[3]),[]).append(event)
    if not lanes:raise ValueError('MIDI contains no pitched notes')
    # Prefer the highest substantial melodic lane; drop percussion and metadata.
    substantial=[notes for notes in lanes.values() if len(notes)>=4] or list(lanes.values())
    notes=max(substantial,key=lambda ns:float(np.median([n[4] for n in ns])))
    first=min(n[1] for n in notes);beats=4*style['meter'][0]*4/style['meter'][1];end=round(beats*ppq)
    track=[['set_tempo',0,int(60e6/style['bpm'])],['time_signature',0,style['meter'][0],int(math.log2(style['meter'][1])),24,8],['patch_change',0,0,74]]
    for note in sorted(notes,key=lambda n:n[1]):
        start=note[1]-first
        if start>=end:break
        track.append(['note',start,min(note[2],end-start),0,note[4],85])
    if len(track)<5:raise ValueError('Need at least two notes in the first four bars')
    return [ppq,track],beats

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--config',type=Path,required=True);parser.add_argument('--max-attempts',type=int,default=16);parser.add_argument('--case');args=parser.parse_args()
    cfg=json.loads(args.config.read_text(encoding='utf8'));r=cfg['round'];out=LAB/('revision-'+r);trials=out/'trials';dest=out/'generated'
    trials.mkdir(parents=True,exist_ok=True);dest.mkdir(exist_ok=True)
    snapshot=out/'review-source.json'
    if not snapshot.exists():snapshot.write_bytes((LAB/'feedback.json').read_bytes())
    torch.set_num_threads(4)
    report(activity='Загрузка модели')
    model=MIDIModel.from_pretrained(str(RUNTIME/'model'),config=MIDIModelConfig.from_json_file(RUNTIME/'model/config.json'),torch_dtype=torch.float16,local_files_only=True).to('cuda').eval()
    missing=[];audit=[];selected=[(i,p) for i,p in enumerate(cfg['prompts']) if not args.case or p['theme']==args.case]
    report(0,len(selected))
    for completed,(index,p) in enumerate(selected):
        ident=f'r{int(r)}-sky-{p["theme"]}-1'
        if (dest/(ident+'.json')).exists():
            report(completed+1,len(selected));print('Keeping',ident,flush=True);continue
        style=copy.deepcopy(p);style.update(id=f'r{int(r)}-sky-{p["theme"]}',source='skytnt',pitchSpan=17,gridBeats=.5,targetBars=p.get('targetBars',8))
        primer_file=p.get('primerFile') or cfg.get('primerFile')
        score,prompt_beats=imported_primer(out/primer_file,style) if primer_file else make_primer(style)
        tokens=model.tokenizer.tokenize(score)[:-1];generate=sampler(model,style);chosen=None
        for attempt in range(args.max_attempts):
            report(completed,len(selected),item=p['title'],activity='Продолжение MIDI',attempt=attempt+1,events=0)
            seed=cfg['seedBase']+10000+index*100+attempt;path=trials/f'{ident}-{seed}.json'
            if path.exists():record=json.loads(path.read_text(encoding='utf8'))
            else:
                started=time.time();sequences=list(tokens)
                print('Generating',ident,'attempt',attempt+1,flush=True)
                with torch.inference_mode():
                    for seq in generate(np.asarray(tokens,dtype=np.int64),batch_size=1,max_len=len(tokens)+160,temp=.94,top_p=.95,top_k=24,disable_patch_change=True,disable_control_change=True,disable_channels=list(range(1,16)),generator=torch.Generator('cuda').manual_seed(seed)):
                        sequences.append(seq[0].tolist())
                        if (len(sequences)-len(tokens))%8==0:report(completed,len(selected),item=p['title'],activity='Продолжение MIDI',attempt=attempt+1,events=len(sequences)-len(tokens))
                full=model.tokenizer.detokenize(sequences);ppq=full[0]
                notes=[dict(start=e[1]/ppq-prompt_beats,duration=e[2]/ppq,channel=e[3],pitch=e[4],velocity=e[5]) for t in full[1:] for e in t if e[0]=='note' and e[1]/ppq>=prompt_beats]
                lead,length,edits=shape_lead(notes,style,bars=style['targetBars'],author_cadence=False)
                arranged,chords=harmony(lead,style,length,force_dominant_end=False);qc=quality(arranged,style,length)
                record=dict(seed=seed,style=style,notes=arranged,rawLead=notes,beats=length,authoredCadenceNotes=edits,chords=chords,qc=qc,generationSeconds=time.time()-started,generatedEvents=len(sequences)-len(tokens))
                path.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8');path.with_suffix('.mid').write_bytes(MIDI.score2midi(full))
            audit.append(dict(id=path.stem,qc=record['qc']));print(ident,'QC',record['qc']['pass'],record['qc']['reasons'],flush=True)
            if record['qc']['pass'] or __import__('os').environ.get('MUSIC_PUBLISH_FAILED')=='1':chosen=(record,path);break
        if not chosen:missing.append(ident);report(completed+1,len(selected));continue
        record,path=chosen
        style.update(title=p['title']+' · SkyTNT',tags=['SkyTNT',p['key'],f'{style["targetBars"]} тактов'],brief=p['brief']+' Ведущий голос сгенерирован по отдельному нотному зачину; сопровождение добавлено после.')
        if primer_file:style.update(seedFile=p.get('primerName') or cfg.get('primerName','uploaded.mid'),seedSha256=hashlib.sha256((out/primer_file).read_bytes()).hexdigest())
        result=dict(id=ident,style=style,round=r,variant='A',variantLabel='SkyTNT',seed=record['seed'],temperature=.94,model='skytnt/midi-model-tv2o-medium',modelRevision='0f8f265d4330f4e46527ac2313200254c5757f5f',codeRevision='f504d5cb58f769ab0f2909c679238f6621034573',sampler='fp32; scale/range/eighth-note masks; lead only',promptTicks=0,ppq=480,generatedEvents=record['generatedEvents'],generationSeconds=record['generationSeconds'],durationBeats=record['beats'],notes=[dict(t=round(n['start']*480),duration=round(n['duration']*480),channel=n['channel'],pitch=n['pitch'],velocity=n['velocity']) for n in record['notes']],reviewQC=record['qc'],cadenceEdits=0,adaptationStatus='checked-draft',trialFile=path.name,musicalBrief=p['brief'])
        if not record['qc']['pass']:result['adaptationStatus']='flagged-draft'
        (dest/(ident+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
        (dest/(ident+'-raw.mid')).write_bytes(path.with_suffix('.mid').read_bytes());(dest/(ident+'-primer.mid')).write_bytes(MIDI.score2midi(score))
        if primer_file:
            (dest/(ident+'-seed.mid')).write_bytes((out/primer_file).read_bytes())
        print('Selected',ident,flush=True)
        report(completed+1,len(selected))
    (out/'sky-generation-audit.json').write_text(json.dumps(dict(trials=audit,missing=missing),indent=2),encoding='utf8')
    if missing:raise SystemExit('No QC pass: '+', '.join(missing))

if __name__=='__main__':main()
