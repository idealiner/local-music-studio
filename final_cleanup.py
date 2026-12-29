"""Optional reference-informed vocal cleanup. No synthesis, tuning or time edits."""
from math import gcd
import numpy as np


def _runs(mask):
    edges=np.diff(np.r_[False,mask,False].astype(np.int8))
    return list(zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)))


def _pitch(audio,sr,frames):
    """Conservative periodicity estimate; unreliable/noisy frames remain unvoiced."""
    if sr!=16000:
        from scipy.signal import resample_poly
        d=gcd(sr,16000);audio=resample_poly(audio,16000//d,sr//d)
    audio=np.asarray(audio,dtype=np.float64)
    width=1024;hop=160;lo=8;hi=320
    padded=np.pad(audio,(width//2,width//2+hop),mode='constant')
    pitch=np.zeros(frames);confidence=np.zeros(frames)
    for offset in range(0,frames,256):
        indices=(np.arange(offset,min(frames,offset+256))*hop)[:,None]+np.arange(width)
        block=padded[indices];block=block-block.mean(axis=1,keepdims=True)
        fft=np.fft.rfft(block,n=2048,axis=1)
        ac=np.fft.irfft(fft*fft.conjugate(),n=2048,axis=1)[:,:hi+2]
        energy=np.cumsum(block*block,axis=1)
        lags=np.arange(hi+2)
        left=energy[:,width-1-lags]
        right=energy[:,-1,None]-np.c_[np.zeros(len(block)),energy[:,:hi+1]]
        corr=ac/np.sqrt(np.maximum(left*right,1e-24))
        local=(corr[:,lo:hi+1]>corr[:,lo-1:hi]) & (corr[:,lo:hi+1]>=corr[:,lo+1:hi+2])
        values=np.where(local,corr[:,lo:hi+1],-1.)
        best=values.max(axis=1)
        choices=local & (values>=np.maximum(.90,best[:,None]-.025))
        valid=choices.any(axis=1) & (np.mean(block*block,axis=1)>10**(-55/10))
        chosen=np.argmax(choices,axis=1)+lo
        rows=np.arange(len(block));ym=corr[rows,chosen-1];y=corr[rows,chosen];yp=corr[rows,chosen+1]
        curvature=ym-2*y+yp
        shift=np.divide(.5*(ym-yp),curvature,out=np.zeros_like(y),where=abs(curvature)>1e-10)
        estimate=16000/(chosen+np.clip(shift,-.5,.5))
        pitch[offset:offset+len(block)]=np.where(valid,estimate,0.)
        confidence[offset:offset+len(block)]=np.where(valid,y,0.)
    return pitch,confidence


def _fade(envelope,start,end,fade):
    start=max(0,int(round(start)));end=min(len(envelope),int(round(end)));fade=min(int(fade),(end-start)//2)
    if fade<2:return
    curve=np.zeros(end-start,dtype=np.float32)
    ramp=np.cos(np.linspace(0,np.pi/2,fade))**2
    curve[:fade]=ramp;curve[-fade:]=ramp[::-1]
    envelope[start:end]=np.minimum(envelope[start:end],curve)



def _isolated_regions(regions):
    """Merge nearby detections, then reject groups longer than one tiny glitch."""
    groups=[]
    for event in sorted(regions,key=lambda x:x['start_seconds']):
        if groups and event['start_seconds']<=groups[-1]['end_seconds']+.020001:
            group=groups[-1];group['end_seconds']=max(group['end_seconds'],event['end_seconds'])
            group['confidence']=min(group['confidence'],event['confidence'])
            group['detections']+=1
        else:groups.append({**event,'detections':1})
    allowed=[r for r in groups if r['end_seconds']-r['start_seconds']<=.120001]
    rejected=sum(r['detections'] for r in groups if r['end_seconds']-r['start_seconds']>.120001)
    return allowed,rejected


def cleanup_vocal(vocal,reference,sr,expected_pitch,strength="gentle"):
    """Mute quiet gaps and bounded residual upward octave errors, with fades.

    Acts on the vocal stem before it is recombined with backing. Pitch evidence
    is required on both sides; long notes, vibrato, uncertain estimates and
    already repaired notes are retained. Removing a short voiced interval can
    remove part of a syllable, so keep this finishing effect opt-in.
    """
    if strength not in ('gentle','strong'):raise ValueError('Choose Gentle or Strong cleanup.')
    vocal=np.asarray(vocal);reference=np.asarray(reference);expected=np.asarray(expected_pitch)
    if vocal.ndim!=1 or reference.shape!=vocal.shape or expected.ndim!=1 or len(vocal)<sr//2:
        raise ValueError('Cleanup requires matching mono vocal/reference audio.')
    if not np.isfinite(vocal).all() or not np.isfinite(reference).all() or not np.isfinite(expected).all() or (expected<0).any():
        raise ValueError('Cleanup received invalid audio or pitch data.')
    click_report={'events':[],'changed_samples':0}
    original_vocal=vocal
    if strength=='strong':
        from restoration import remove_clicks
        vocal,click_report=remove_clicks(vocal,sr)
    frames=int(np.ceil(len(vocal)/sr*100))
    if len(expected)<frames or len(expected)>frames+2:
        raise ValueError('Reference pitch is not aligned with the vocal.')
    expected=expected[:frames]
    boundaries=np.minimum(np.rint(np.arange(frames+1)*sr/100).astype(int),len(reference))
    squared=np.r_[0.,np.cumsum(reference.astype(np.float64)**2)]
    rms=np.sqrt((squared[boundaries[1:]]-squared[boundaries[:-1]])/np.maximum(1,np.diff(boundaries)))
    db=20*np.log10(np.maximum(rms,1e-10))
    active=float(np.quantile(db,.9));gentle_threshold=max(-65.,min(-48.,active-35.))
    strong=strength=='strong'
    threshold=max(-52.,min(-36.,active-23.)) if strong else gentle_threshold
    guard=.015 if strong else .03
    gap_fade=.020 if strong else .015
    minimum_gap=8 if strong else 12
    quiet=(db<threshold) & ((expected<=0)|(db<-65.))
    envelope=np.ones(len(vocal),dtype=np.float32);gaps=[]
    for start,end in _runs(quiet):
        if end-start<minimum_gap:continue
        # Keep 30 ms either side of a phrase, then fade within the quiet gap.
        a=boundaries[start]+round(guard*sr);b=boundaries[end]-round(guard*sr)
        if b-a<round(.05*sr):continue
        _fade(envelope,a,b,round(gap_fade*sr))
        gaps.append({'start_seconds':a/sr,'end_seconds':b/sr})
    observed,confidence=_pitch(vocal,sr,frames)
    voiced=(expected>0)&(observed>0)
    delta=np.zeros(frames);delta[voiced]=12*np.log2(observed[voiced]/expected[voiced])
    candidate=voiced & (confidence>=.90) & ((abs(delta-12)<2)|(abs(delta-24)<2))
    proposed=[]
    for start,end in _runs(candidate):
        if not 2<=end-start<=6 or start<6 or end+6>=frames:continue
        notes=12*np.log2(expected[start-6:end+6]) if (expected[start-6:end+6]>0).all() else None
        if notes is None or np.max(np.abs(np.diff(notes)))>3:continue
        before=slice(start-6,start);after=slice(end,end+6)
        if not (expected[start-6:end+6]>0).all():continue
        # Require normal agreement before and after this isolated output glitch.
        if np.sum(voiced[before] & (abs(delta[before])<2))<4:continue
        if np.sum(voiced[after] & (abs(delta[after])<2))<4:continue
        a=max(0,boundaries[start]-round(.03*sr));b=min(len(vocal),boundaries[end]+round(.03*sr))
        proposed.append({'start_seconds':a/sr,'end_seconds':b/sr,'confidence':float(np.mean(confidence[start:end]))})
    # Bound automatic removal so a poor conversion cannot silence entire lines.
    spectral_regions=[dict(event) for event in proposed]
    raw_candidates=len(proposed)
    proposed,rejected_groups=_isolated_regions(proposed)
    budget=max(.15,len(vocal)/sr*.01);used=0.;glitches=[]
    for event in sorted(proposed,key=lambda x:x['confidence'],reverse=True):
        length=event['end_seconds']-event['start_seconds']
        if used+length>budget:continue
        used+=length;glitches.append(event)
        _fade(envelope,event['start_seconds']*sr,event['end_seconds']*sr,round(.01*sr))
    glitches.sort(key=lambda x:x['start_seconds'])
    restoration_report={'enabled':False}
    if strong:
        from restoration import spectral_restore
        vocal,restoration_report=spectral_restore(vocal,sr,expected,observed,db,
            min(-48.,gentle_threshold+6),spectral_regions)
        restoration_report.update(enabled=True,click_repair=click_report)
    output=vocal*envelope
    metrics={'enabled':True,'strength':strength,'restoration':restoration_report,'algorithm':'reference-informed-fades-v1','quiet_threshold_dbfs':threshold,
             'phrase_gaps':gaps,'glitch_regions':glitches,'unselected_glitch_candidates':len(proposed)-len(glitches),'rejected_adjacent_detections':rejected_groups,'raw_glitch_candidates':raw_candidates,
             'max_glitch_span_ms':120,'gap_fade_ms':round(gap_fade*1000),'glitch_fade_ms':10,
             'faded_samples':int(np.count_nonzero(envelope<1)),'changed_samples':int(np.count_nonzero(output!=original_vocal)),'total_samples':len(vocal),
             'duration_unchanged':True,'outside_fades_bit_identical':bool(np.array_equal(output[envelope==1],original_vocal[envelope==1]))}
    return output,metrics,{'gain':envelope,'expected_pitch':expected,'observed_pitch':observed,'confidence':confidence}
