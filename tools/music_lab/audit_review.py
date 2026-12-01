import collections,math

def metrics(notes,style,beats):
    scale={(style['root']+d)%12 for d in style['scale']}
    lead=sorted([n for n in notes if n['channel']==0],key=lambda n:n['start'])
    duration=sum(n['duration'] for n in lead)
    bad=sum(n['duration'] for n in lead if n['pitch']%12 not in scale)
    end=0;gap=0
    for n in lead:gap=max(gap,n['start']-end);end=max(end,n['start']+n['duration'])
    gap=max(gap,beats-end)
    bar=style['meter'][0]*4/style['meter'][1]
    signatures=[]
    for b in range(int(beats/bar)):
        signatures.append(tuple((round((n['start']-b*bar)*16),round(n['duration']*16),n['pitch']) for n in lead if b*bar<=n['start']<(b+1)*bar))
    hist=collections.Counter(signatures);dominance=max(hist.values(),default=0)/max(1,len(signatures))
    repeated=sum(a==b and bool(a) for a,b in zip(signatures,signatures[1:]))/max(1,len(signatures)-1)
    offgrid=sum(abs(n['start']*4-round(n['start']*4))>.15 for n in lead)/max(1,len(lead))
    step=.125;clash=0;overlap=0
    for i in range(math.ceil(beats/step)):
        t=i*step;active={c:[n['pitch'] for n in notes if n['channel']==c and n['start']<=t<n['start']+n['duration']] for c in range(3)}
        if active[0] and active[2]:
            overlap+=1
            if (max(active[0])-min(active[2]))%12 in [1,2,6,10,11]:clash+=1
    return dict(notes=len(lead),outOfScale=round(bad/max(.001,duration),3),maxLeadGapBeats=round(gap,2),dominantBarShare=round(dominance,3),adjacentIdenticalBars=round(repeated,3),offSixteenthGrid=round(offgrid,3),leadBassDissonance=round(clash/max(1,overlap),3))
