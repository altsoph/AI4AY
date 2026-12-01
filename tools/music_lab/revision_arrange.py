"""Short-form arrangement and explicit musical sanity checks for review round two."""
import collections
import math
from audit_review import metrics

def shape_lead(notes,style,bars=8,author_cadence=True):
    bar=style['meter'][0]*4/style['meter'][1];length=bars*bar
    lead=sorted([dict(n) for n in notes if n['channel']==0 and 0<=n['start']<length],key=lambda n:n['start'])
    grid=style.get('gridBeats',.5 if style['meter']==[6,8] else .25)
    cleaned=[]
    for n in lead:
        n['start']=round(n['start']/grid)*grid
        n['duration']=max(grid,round(n['duration']/grid)*grid)
        if n['start']>=length:continue
        if cleaned and cleaned[-1]['start']==n['start']:continue
        if cleaned:cleaned[-1]['duration']=min(cleaned[-1]['duration'],n['start']-cleaned[-1]['start'])
        n['duration']=min(n['duration'],length-n['start']);cleaned.append(n)
    if not cleaned:return [],length,0
    if not author_cadence:return cleaned,length,0
    # Explicitly authored cadence is recorded, never represented as model output.
    scale=[style['root']+d for d in style['scale']]
    tonic=min([style['root']+o*12 for o in range(-1,3)],key=lambda p:abs(p-cleaned[0]['pitch']))
    cleaned[0]['pitch']=tonic;cleaned[0]['start']=0
    cutoff=length-2
    cleaned=[n for n in cleaned if n['start']<cutoff]
    for n in cleaned:n['duration']=min(n['duration'],cutoff-n['start'])
    leading=tonic-12+style['scale'][6]
    cleaned.extend([dict(channel=0,pitch=tonic+2,start=cutoff,duration=1,velocity=83),dict(channel=0,pitch=leading,start=cutoff+1,duration=1,velocity=80)])
    return cleaned,length,3

def harmony(lead,style,length,force_dominant_end=True):
    bar=style['meter'][0]*4/style['meter'][1];scale=style['scale'];root=style['root'];result=list(lead)
    def pitch(degree,octave=-2):return root+scale[degree%7]+12*(degree//7+octave)
    def active(t):return next((n['pitch'] for n in lead if n['start']<=t<n['start']+n['duration']),None)
    consonant={0,3,4,5,7,8,9};chords=[];last=0
    for b in range(round(length/bar)):
        start=b*bar;inside=[n for n in lead if start<=n['start']<start+bar]
        def score(degree):
            pcs={pitch(degree+d)%12 for d in [0,2,4]};value=0
            for n in inside:
                weight=n['duration']*(2 if abs(n['start']-round(n['start']))<.01 else 1)
                value+=weight*(2 if n['pitch']%12 in pcs else -.4)
            value-=.2*min(abs(degree-last),7-abs(degree-last))
            if b==0 and degree==0:value+=4
            return value
        degree=4 if force_dominant_end and b==round(length/bar)-1 else max([0,3,4,5,1],key=score);last=degree;chords.append(degree)
        step=1.5 if style['meter']==[6,8] else 1 if style['meter']==[3,4] else 2
        for j in range(math.ceil(bar/step)):
            t=start+j*step;p=pitch(degree+(4 if j%2 else 0));melody=active(t)
            options=[pitch(degree+d) for d in [0,4,2]]
            if melody is not None:p=min(options,key=lambda q:(0 if (melody-q)%12 in consonant else 20)+abs(q-p))
            result.append(dict(channel=2,pitch=p,start=t,duration=min(step*.78,length-t),velocity=68))
        # A soft, single answering tone; no rapid chord arpeggiator.
        for offset in ([1.5] if bar<=3 else [1,3]):
            t=start+offset
            if t>=length:continue
            candidates=[pitch(degree+d,-1) for d in [2,4,7]];melody=active(t)
            candidates=[p for p in candidates if melody is None or (melody-p)%12 in consonant]
            if candidates:result.append(dict(channel=1,pitch=candidates[0],start=t,duration=.5,velocity=48))
    return result,chords

def quality(notes,style,length):
    result=metrics(notes,style,length);lead=sorted([n for n in notes if n['channel']==0],key=lambda n:n['start'])
    jumps=[abs(a['pitch']-b['pitch']) for a,b in zip(lead,lead[1:])]
    result['largeLeapShare']=round(sum(j>7 for j in jumps)/max(1,len(jumps)),3)
    # Compare pitch/rhythm bigrams, not only exact bars (durations can vary slightly).
    seq=[(n['pitch'],round(n['duration']*4)) for n in lead]
    fourgrams=collections.Counter(tuple(seq[i:i+4]) for i in range(len(seq)-3))
    result['mostRepeatedFourNotes']=max(fourgrams.values(),default=0)
    result['reasons']=[]
    if result['outOfScale']>.07:result['reasons'].append('out_of_key')
    if result['maxLeadGapBeats']>2:result['reasons'].append('melody_gap')
    if result['dominantBarShare']>.4:result['reasons'].append('repeated_bars')
    if result['mostRepeatedFourNotes']>5:result['reasons'].append('repeated_phrase')
    if result['largeLeapShare']>.22:result['reasons'].append('many_large_leaps')
    if result['notes']<20:result['reasons'].append('too_few_notes')
    result['pass']=not result['reasons']
    result['rankCost']=round(result['dominantBarShare']*2+result['adjacentIdenticalBars']+result['largeLeapShare']+result['maxLeadGapBeats']*.15+result['leadBassDissonance']*.3,4)
    return result
