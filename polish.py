"""Conservative, deterministic processing of existing audio; no model inference."""
import math
import audioop
import re
import wave
from pathlib import Path
from config import tool

# No pitch shifting, time stretching, synthesis, stereo widening or added reverb.
FILTERS=('highpass=f=25:p=2,'
         'equalizer=f=280:t=o:w=1:g=-0.8,'
         'equalizer=f=3000:t=o:w=1:g=0.5,'
         'acompressor=threshold=0.25:ratio=1.3:attack=25:release=180:makeup=1:knee=2:link=maximum:detection=rms,'
         'alimiter=limit=0.95:attack=5:release=100:level=false:latency=true')


def ffmpeg():
    return [tool('ffmpeg'),'-nostdin','-hide_banner','-nostats','-y','-protocol_whitelist','file,pipe']


def frames(path):
    with wave.open(str(path),'rb') as f:return f.getnframes(),f.getframerate(),f.getnchannels()


def loudness(path,log_path,deadline,run):
    with log_path.open('w') as log:
        run([*ffmpeg(),'-i',str(path),'-af','ebur128=peak=none','-f','null','-'],log,deadline)
    matches=re.findall(r'\bI:\s*(-?\d+(?:\.\d+)?)\s+LUFS',log_path.read_text(errors='replace'))
    if not matches:raise RuntimeError('Could not measure the comparison loudness.')
    value=float(matches[-1])
    if not math.isfinite(value):raise RuntimeError('No measurable audio for comparison.')
    return value


def peak_db(path):
    peak=0
    with wave.open(str(path),'rb') as f:
        width=f.getsampwidth()
        while block:=f.readframes(65536):peak=max(peak,audioop.max(block,width))
    return 20*math.log10(max(peak,1)/(2**(width*8-1)))


def polish_audio(source,output,deadline,run):
    """Keep exact decoded frame count and create a level-matched reference."""
    source=Path(source);output=Path(output);job=output.parent
    count,rate,channels=frames(source)
    if rate!=48000 or channels!=2:raise ValueError('Polish requires the prepared stereo 48-kHz audio.')
    raw=job/'polish-processed.wav'
    with (job/'polish.log').open('w') as log:
        run([*ffmpeg(),'-loglevel','error','-i',str(source),'-af',FILTERS+f',apad=whole_len={count},atrim=end_sample={count}',
             '-ar','48000','-ac','2','-c:a','pcm_s16le',str(raw)],log,deadline)
    original_i=loudness(source,job/'polish-original-loudness.log',deadline,run)
    polished_i=loudness(raw,job/'polish-result-loudness.log',deadline,run)
    # Match both versions to a comfortable level, limited by either version's headroom.
    target=min(-18.,original_i-1.5-peak_db(source),polished_i-1.5-peak_db(raw))
    reference=job/'comparison-original.wav'
    for src,dest,gain in [(source,reference,target-original_i),(raw,output,target-polished_i)]:
        with (job/('polish-reference-gain.log' if dest==reference else 'polish-output-gain.log')).open('w') as log:
            run([*ffmpeg(),'-loglevel','error','-i',str(src),'-af',f'volume={gain:.3f}dB',
                 '-c:a','pcm_s16le',str(dest)],log,deadline)
        if frames(dest)!=(count,rate,channels):raise RuntimeError('Polish did not preserve the prepared audio length.')
    measured=loudness(output,job/'polish-final-loudness.log',deadline,run)
    matched=loudness(reference,job/'polish-reference-loudness.log',deadline,run)
    if abs(measured-matched)>.3:raise RuntimeError('The listening comparison could not be loudness-matched.')
    raw.unlink()  # Only our intermediate; the source and comparison remain.
    return {'method':'gentle-eq-compression-limiter-v1','ai_generation':False,'filters':FILTERS,
            'pitch_shift':False,'time_stretch':False,'limiter_delay_compensated':True,
            'input_frames':count,'output_frames':count,'sample_rate':rate,
            'original_lufs':original_i,'processed_lufs':polished_i,'comparison_target_lufs':target,
            'original_comparison_gain_db':target-original_i,'result_gain_db':target-polished_i,
            'result_lufs':measured,'reference_lufs':matched,'loudness_difference_lu':abs(measured-matched),
            'comparison_reference':str(reference)}
