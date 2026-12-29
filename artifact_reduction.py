"""Targeted bounded octave-burst repair. No tuning or blanket smoothing."""
import numpy as np


def repair_octave_bursts(f0):
    source=np.asarray(f0)
    if source.ndim!=1 or not np.isfinite(source).all() or (source<0).any():
        raise ValueError('Expected finite nonnegative pitch frames.')
    result=source.copy();notes=np.full(len(source),np.nan);voiced=source>0
    notes[voiced]=12*np.log2(source[voiced]/440.)
    events=[];last_end=0
    for start in np.flatnonzero((np.diff(notes)>7)&(np.diff(notes)<27))+1:
        if start<8 or start<last_end:continue
        left=notes[start-8:start]
        if not np.isfinite(left).all() or np.ptp(left)>2:continue
        for end in range(start+2,min(start+16,len(source)-8)):
            right=notes[end:end+8];inside=notes[start:end]
            if not np.isfinite(right).all() or np.ptp(right)>2:continue
            if abs(np.median(right)-np.median(left))>1.5 or not np.isfinite(inside).all():continue
            baseline=np.linspace(notes[start-1],notes[end],end-start+2)[1:-1]
            delta=inside-baseline
            if np.min(delta)<7 or np.max(delta)>27:continue
            octaves=int(np.rint(np.median(delta)/12))
            if octaves not in (1,2) or not np.all(abs(delta-octaves*12)<2):continue
            if notes[end-1]-notes[end]<7:continue
            # Move the local contour by an exact octave, preserving its modulation.
            result[start:end]=source[start:end]/(2**octaves)
            events.append({'start_frame':int(start),'end_frame':int(end),'octaves_removed':octaves})
            last_end=end;break
    return result,events

# The settings selected in the user's local C comparison.
INDEX_RATE = 0.45
PROTECT = 0.20


def install_voicing_aware_pitch(pipeline, tracker):
    """Restore tracker voicing after the upstream pitch-gap interpolation.

    This lets breath/consonant protection act on actual unvoiced frames.
    Voiced pitch and its modulation are left untouched here.
    """
    original = pipeline.get_f0
    def get_f0(*args, **kwargs):
        coarse, continuous = original(*args, **kwargs)
        observed = tracker.last_pitch
        if observed is None or len(observed) != len(continuous):
            raise RuntimeError('Pitch/voicing alignment changed; artifact reduction stopped safely.')
        unvoiced = observed == 0
        coarse = coarse.copy();continuous = continuous.copy()
        coarse[unvoiced] = 1
        continuous[unvoiced] = 0
        return coarse, continuous
    pipeline.get_f0 = get_f0
