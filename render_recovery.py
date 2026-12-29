"""Inspect saved render state honestly: progress records are not engine checkpoints."""
import json
import hashlib
from pathlib import Path
import re

def generation_progress(text):
    steps=re.findall(r'\[DiT\] Step (\d+)/(\d+)',text)
    phase='Loading local models'
    if '[VAE] Tiled decode' in text or '[VAE] Graph:' in text:phase='Decoding final audio'
    elif steps:phase=f'Working on generation step {steps[-1][0]} of {steps[-1][1]}'
    elif '[VAE-Enc]' in text:phase='Encoding the reference audio'
    checkpoint='[Checkpoint]' in text
    if checkpoint:
        events=re.findall(r'\[Checkpoint\] ([^\n]+)',text)
        if events:phase=events[-1]
    result={'phase':phase,'resume_supported':checkpoint,'audio_written_only_at_completion':not checkpoint}
    if steps:result.update(current_step=int(steps[-1][0]),total_steps=int(steps[-1][1]))
    return result

def saved_audio_for_attempt(jobs,request,report):
    """Find a completed result matching the input or its exact exported audio hash."""
    source=Path(request.get('source',''))
    music=request.get('vocal_mode','instrumental')=='instrumental'
    for folder in sorted(Path(jobs).glob('*'),reverse=True):
        try:
            old=json.loads((folder/'report.json').read_text())
            spec=json.loads((folder/'request.json').read_text())
            if old.get('status')!='complete' or not (folder/'result.wav').is_file():continue
            if music!=(spec.get('vocal_mode','instrumental')=='instrumental'):continue
            same_source=Path(spec.get('source',''))==source
            exported_input=bool(report.get('source_sha256_before')) and old.get('output_sha256')==report['source_sha256_before']
            if same_source or exported_input:
                if old.get('output_sha256'):
                    with (folder/'result.wav').open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
                    if digest!=old['output_sha256']:continue
                reference=folder/('comparison-original.wav' if old.get('music_process')=='polish' else 'original.wav')
                return {'result':folder/'result.wav','reference':reference,'source_name':Path(spec['source']).name,
                        'polished':old.get('music_process')=='polish'}
        except (OSError,ValueError,KeyError,TypeError):continue
    return None
