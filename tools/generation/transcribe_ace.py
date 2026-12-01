"""Arrange a detected melody from ACE audio, retaining every intermediate."""
import json
import argparse
import os
from pathlib import Path
import numpy as np
import librosa
import mido
from scipy.ndimage import median_filter
from revision_arrange import shape_lead,harmony,quality

ROOT=Path(__file__).resolve().parents[2];LAB=Path(os.environ.get('AI4AY_DATA',os.environ.get('MUSIC_LAB_DIR',str(ROOT/'data'))));ROUND=LAB/'revision-02';SOURCE=ROUND/'ace-audio';DEST=ROUND/'generated'

def write_midi(path,notes,bpm):
    mid=mido.MidiFile(ticks_per_beat=480);track=mido.MidiTrack();mid.tracks.append(track)
    track.append(mido.MetaMessage('set_tempo',tempo=mido.bpm2tempo(bpm)));events=[]
    for n in notes:
        events.extend([(round(n['start']*480),True,n),(round((n['start']+n['duration'])*480),False,n)])
    previous=0
    for tick,on,n in sorted(events,key=lambda e:(e[0],e[1])):
        track.append(mido.Message('note_on' if on else 'note_off',channel=n.get('channel',0),note=n['pitch'],velocity=n.get('velocity',80) if on else 0,time=max(0,tick-previous)));previous=tick
    mid.save(path)

def notes_from_audio(path,cache):
    if cache.exists():return json.loads(cache.read_text())
    y,sr=librosa.load(path,sr=22050,mono=True);hop=256
    f0,voiced,prob=librosa.pyin(y,sr=sr,fmin=130.81,fmax=2093.01,frame_length=2048,hop_length=hop,n_thresholds=32)
    valid=voiced&np.isfinite(f0)&(prob>=.35)
    pitches=np.where(valid,np.rint(librosa.hz_to_midi(np.nan_to_num(f0,nan=440))).astype(int),-1)
    # Suppress <35ms pitch flicker; do not fill substantial silence with notes.
    pitches=median_filter(pitches,size=3)
    notes=[];i=0
    while i<len(pitches):
        j=i+1
        while j<len(pitches) and pitches[j]==pitches[i]:j+=1
        if pitches[i]>=0 and (j-i)*hop/sr>=.065:
            notes.append(dict(start=i*hop/sr,duration=(j-i)*hop/sr,pitch=int(pitches[i]),channel=0,velocity=82,confidence=float(np.mean(prob[i:j]))))
        i=j
    result=dict(notes=notes,voicedShare=float(np.mean(valid)),medianConfidence=float(np.median(prob[valid])) if np.any(valid) else 0,seconds=len(y)/sr)
    cache.write_text(json.dumps(result,indent=2),encoding='utf8');return result

def fit_tempo(notes,requested):
    starts=np.array([n['start'] for n in notes]);starts-=starts[0]
    choices=[]
    for bpm in np.arange(requested*.9,requested*1.1+.01,.25):
        beats=starts*bpm/60;errors=np.abs(beats*4-np.rint(beats*4))/4
        cost=float(np.median(errors))+.04*abs(bpm/requested-1)
        choices.append((cost,float(bpm),float(np.median(errors))))
    return min(choices)[1:]

def fit_key(notes,style):
    """Infer only when the requested key substantially contradicts detected notes."""
    total=sum(n['duration'] for n in notes) or 1
    def outside(root,scale):return sum(n['duration'] for n in notes if (n['pitch']-root)%12 not in scale)/total
    before=outside(style['root'],style['scale']);report=dict(requestedKey=style['key'],requestedOutOfScale=before,changed=False)
    if before<=.07:return style,report
    candidates=[]
    for mode,scale in [('major',[0,2,4,5,7,9,11]),('natural minor',[0,2,3,5,7,8,10]),('harmonic minor',[0,2,3,5,7,8,11])]:
        for pc in range(12):
            bad=outside(pc,scale);tonic=sum(n['duration'] for n in notes if n['pitch']%12==pc)/total
            candidates.append((bad*5-tonic*.05+(0 if pc==style['root']%12 else .002),bad,pc,mode,scale))
    _,bad,pc,mode,scale=min(candidates)
    if before-bad>.05 and bad<=.07:
        style=dict(style,root=60+pc,scale=scale)
        report.update(changed=True,inferredKey=['C','C#','D','Eb','E','F','F#','G','Ab','A','Bb','B'][pc]+' '+mode,inferredOutOfScale=bad)
    return style,report

def main():
    from progress import report as report_progress
    global ROUND,SOURCE,DEST
    parser=argparse.ArgumentParser();parser.add_argument('--round',default='02',type=str);args=parser.parse_args()
    ROUND=LAB/('revision-'+args.round);SOURCE=ROUND/'ace-audio';DEST=ROUND/'generated'
    fresh=args.round!='02';r4=int(args.round)>=4
    DEST.mkdir(exist_ok=True);results=[]
    files=[f for f in sorted(SOURCE.glob('ace-*.json')) if 'prompt' in json.loads(f.read_text(encoding='utf8'))];report_progress(0,len(files))
    for index,file in enumerate(files):
        report_progress(index,len(files),item=file.stem)
        raw=json.loads(file.read_text(encoding='utf8'))
        if 'prompt' not in raw:continue
        ident='r'+str(int(args.round))+'-'+raw['id'];print('Transcribing',ident,flush=True)
        tracked=json.loads((SOURCE/(raw['id']+'-lead.json')).read_text())
        if len(tracked['notes'])<(8 if fresh else 20):results.append(dict(id=ident,passQC=False,reason='too_few_detected_notes',tracking=tracked));continue
        bars=raw['prompt'].get('targetBars',8)
        bpm,grid_error=fit_tempo(tracked['notes'],raw['prompt']['bpm']);style=dict(raw['prompt'],bpm=bpm,targetBars=bars)
        if r4:style['gridBeats']=.5
        origin=tracked['notes'][0]['start'];bar=style['meter'][0]*4/style['meter'][1];length=bars*bar
        trials=[]
        for offset in np.arange(0,max(1,int((tracked['seconds']-origin)*bpm/60-length)+1),bar):
            start=origin+offset*60/bpm
            notes=[dict(n,start=(n['start']-start)*bpm/60,duration=n['duration']*bpm/60) for n in tracked['notes'] if start<=n['start']<start+length*60/bpm]
            lead,length,edits=shape_lead(notes,style,bars=bars,author_cadence=not fresh)
            actual_style,key_report=fit_key(lead,style) if r4 else (style,{})
            arranged,chords=harmony(lead,actual_style,length,force_dominant_end=not fresh);qc=quality(arranged,actual_style,length)
            if grid_error>.1:qc['reasons'].append('unstable_transcription_grid');qc['pass']=False
            trials.append((not qc['pass'],qc['rankCost'],start,notes,arranged,qc,edits,actual_style,key_report))
        _,_,start,notes,arranged,qc,edits,actual_style,key_report=min(trials,key=lambda t:t[:2])
        report=dict(id=ident,tracking={k:v for k,v in tracked.items() if k!='notes'},fittedBpm=bpm,medianOnsetGridErrorBeats=grid_error,sourceWindowStart=start,qc=qc,keyInference=key_report)
        if r4:style=actual_style
        results.append(report)
        print(ident,report,flush=True)
        # Round 3 compares paired prompts through ORIGINAL AUDIO first. Keep both
        # originals even when their draft transcriptions fail round-2 heuristics.
        # Record failed QC visibly; do not silently relabel failures as passes.
        if not qc['pass'] and not fresh:continue
        style.update(id=raw['prompt']['id'],title=raw['prompt']['title'],source='ace-step',tags=['ACE → MIDI → AY','8 тактов'],brief='ACE-Step создала аудиоэскиз. Basic Pitch распознал ноты, из них выбрана ведущая линия. Ритм выровнен; сопровождение и каденция добавлены отдельно. Исходная запись доступна для сравнения.')
        result=dict(id=ident,style=style,variant='A' if ident.endswith('-1') else 'B',seed=raw['seed'],temperature=0,model=raw['model'],modelRevision=raw['modelRevision'],codeRevision=raw['codeRevision'],sampler='ACE DiT turbo 8 steps, shift 3; Basic Pitch ONNX transcription',promptTicks=0,ppq=480,generatedEvents=len(notes),notes=[dict(t=round(n['start']*480),duration=round(n['duration']*480),channel=n['channel'],pitch=n['pitch'],velocity=n['velocity']) for n in arranged],reviewQC=qc,cadenceEdits=edits,transcription=report,originalAudio=ident+'-original.wav')
        if args.round=='03':
            style['brief']='Два запроса на простую мелодию по одному описанию Seeds: A — подробнее, B — короче. Начните с исходного аудио; AY-перенос доступен отдельно.'
            style['tags']=['ACE / Seeds','простая мелодия','A: подробнее / B: короче']
            result.update(round='03',durationBeats=length,preferredRenderer='original',originalDuration=tracked['seconds'],variantLabel='A · подробнее' if ident.endswith('-1') else 'B · короче',promptCaption=raw['prompt']['caption'],seedPromptFile=raw['prompt']['seedPromptFile'],seedPromptSha256=raw['prompt']['seedPromptSha256'],adaptationStatus='checked-draft' if qc['pass'] else 'flagged-draft')
            if not qc['pass']:
                # Do not impose accompaniment in the REQUESTED key when the
                # detected melody disagrees. Retain the original for prompt review.
                result['notes']=[n for n in result['notes'] if n['channel']==0]
                result['arrangementKind']='melody-only'
        if r4:
            style.update(id='r'+str(int(args.round))+'-'+raw['prompt']['id'],title=raw['prompt']['title']+' · ACE',brief=raw['prompt']['brief'],tags=['ACE','акустическая мелодия с сопровождением',f'{bars} тактов'])
            result.update(round=args.round,durationBeats=length,preferredRenderer='original',originalDuration=tracked['seconds'],variantLabel='ACE',promptCaption=raw['prompt']['caption'],adaptationStatus='checked-draft' if qc['pass'] else 'flagged-draft',arrangementKind='full',musicalBrief=raw['prompt']['brief'])
        (DEST/(ident+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
        (DEST/result['originalAudio']).write_bytes((SOURCE/raw['audioFile']).read_bytes())
        write_midi(DEST/(ident+'-raw.mid'),notes,bpm)
    (ROUND/'transcription-audit.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
    report_progress(len(files),len(files))

if __name__=='__main__':main()
