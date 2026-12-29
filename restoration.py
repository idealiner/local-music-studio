"""Optional stronger vocal restoration using existing local NumPy/SciPy only."""
import numpy as np


def remove_clicks(audio,sr):
    from scipy.ndimage import median_filter
    x=np.asarray(audio,dtype=np.float32)
    median=median_filter(x,size=5,mode='reflect');residual=x-median
    width=max(8,round(sr*.02))
    padded=np.pad(np.abs(residual),(0,(-len(x))%width),mode='edge')
    blocks=np.median(padded.reshape(-1,width),axis=1)
    scale=np.repeat(median_filter(blocks,size=3,mode='nearest'),width)[:len(x)]*1.4826
    rms_blocks=np.sqrt(np.mean(np.pad(x*x,(0,(-len(x))%width),mode='edge').reshape(-1,width),axis=1))
    local_rms=np.repeat(rms_blocks,width)[:len(x)]
    # Require an impulse to exceed the surrounding signal as well as the
    # median residual; otherwise ordinary sharp harmonic peaks look like clicks.
    suspect=np.abs(residual)>np.maximum(np.maximum(.015,8*scale),2.5*local_rms)
    edges=np.diff(np.r_[False,suspect,False].astype(np.int8));out=x.copy();events=[]
    for start,end in zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)):
        if end-start>max(1,round(sr*.0005)) or start<2 or end+2>=len(x):continue
        a=start-1;b=end+1
        out[a:b]=np.linspace(x[a-1],x[b],b-a+2)[1:-1]
        events.append({'start_seconds':a/sr,'end_seconds':b/sr})
    return out,{'events':events,'changed_samples':int(np.count_nonzero(out!=x)),'max_click_ms':.5}


def spectral_restore(audio,sr,expected,observed,reference_db,noise_threshold,regions):
    from scipy.signal import stft,istft
    from scipy.ndimage import gaussian_filter,binary_erosion
    x=np.asarray(audio,dtype=np.float32);size=2048;hop=512
    f,t,z=stft(x,fs=sr,nperseg=size,noverlap=size-hop,boundary='zeros',padded=True)
    ix=np.clip(np.rint(t*100).astype(int),0,len(expected)-1)
    quiet=(expected[ix]<=0)&(reference_db[ix]<noise_threshold)
    quiet=binary_erosion(quiet,structure=np.ones(5),border_value=0)
    power=np.abs(z)**2;gain=np.ones(power.shape,dtype=np.float32)
    noise_frames=int(quiet.sum());noise_peak=0.
    if noise_frames>=8:
        noise=np.quantile(power[:,quiet],.5,axis=1).astype(np.float32)
        noise_peak=float(noise.max())
        if noise_peak>1e-16:
            gain=np.sqrt(power/(power+9*noise[:,None]+1e-20))
            gain=np.maximum(gain,10**(-12/20))
            gain=gaussian_filter(gain,sigma=(1.,1.5))
    # Attenuate harmonic bursts in the frequency domain, including suspect
    # clusters too long to safely mute as whole syllables. Preserve lower bins.
    reduction=np.zeros_like(power,dtype=np.float32)
    for event in regions:
        middle=(event['start_seconds']+event['end_seconds'])/2
        k=min(len(expected)-1,max(0,round(middle*100)))
        if expected[k]<=0:continue
        ratio=observed[k]/expected[k] if observed[k]>0 else 2.
        multiple=2 if ratio<3 else 4
        selected=np.flatnonzero((t>=event['start_seconds']-.03)&(t<=event['end_seconds']+.03))
        for frame in selected:
            pitch=expected[ix[frame]]
            if pitch<=0:continue
            time_weight=min(1.,max(0.,(t[frame]-event['start_seconds']+.03)/.02),
                            max(0.,(event['end_seconds']+.03-t[frame])/.02))
            for harmonic in (1,2,3):
                center=pitch*multiple*harmonic
                if center>=sr/2:continue
                spread=max(35.,center*.065)
                band=np.exp(-.5*((f-center)/spread)**2)
                band[f<pitch*1.35]=0
                attenuation=(12. if harmonic==1 else 7.)*time_weight*band
                reduction[:,frame]=np.maximum(reduction[:,frame],attenuation)
    reduction=gaussian_filter(reduction,sigma=(.6,.6))
    gain=np.maximum(gain*10**(-reduction/20),10**(-18/20))
    _,out=istft(z*gain,fs=sr,nperseg=size,noverlap=size-hop,boundary=True)
    out=np.pad(out,(0,max(0,len(x)-len(out))))[:len(x)].astype(np.float32)
    return out,{'noise_profile_frames':noise_frames,'noise_profile_used':bool(noise_frames>=8 and noise_peak>1e-16),
                'max_noise_reduction_db':12,'max_targeted_reduction_db':float(reduction.max()),
                'spectral_candidate_regions':len(regions),'stft_samples':size,'hop_samples':hop,
                'duration_unchanged':len(out)==len(x),'pitch_shift':False}
