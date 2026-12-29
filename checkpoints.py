from lms_files import publish
"""Local engine checkpoints and playable completed steps; no network access."""
import hashlib
import json
from pathlib import Path
import struct
import wave

FORMAT = 'lms-cpu-turbo-checkpoint-v1'


def saved_steps(job):
    """Only published files are offered. The engine validates binary checksums on resume."""
    result=[]
    for path in (Path(job)/'checkpoints').glob('step-*.bin'):
        try:
            step=int(path.stem.split('-')[1])
            with path.open('rb') as stream:
                magic,count,_=struct.unpack('<QQQ',stream.read(24))
            if not 1<=step<=8 or magic!=0x4c4d534350303031 or path.stat().st_size!=24+4*count:continue
            wav=path.with_suffix('.wav');audio=None
            if wav.is_file():
                try:
                    with wave.open(str(wav)) as f:
                        if f.getnchannels()==2 and f.getframerate()==48000 and f.getnframes()>0:
                            audio=str(wav)
                except (OSError,EOFError,wave.Error):pass
            result.append({'step':step,'audio':audio,'checkpoint':str(path)})
        except (OSError,ValueError,struct.error):continue
    return sorted(result,key=lambda item:item['step'])


def resumable(job):
    folder=Path(job)/'checkpoints'
    return (folder/'identity.json').is_file() and ((folder/'reference.bin').is_file() or bool(saved_steps(job)) or any(folder.glob('reference-tile-*.bin')))


def prepare_checkpoints(job, production, model_paths, engine, hash_file):
    folder=Path(job)/'checkpoints';folder.mkdir(mode=0o700,exist_ok=True)
    # Pin every dependency that affects continuation; changing only the session time limit is allowed.
    identity={'format':FORMAT,'production':production,'original_sha256':hash_file(Path(job)/'original.wav'),
              'models':{p.name:hash_file(p) for p in model_paths},'engine_sha256':hash_file(engine)}
    path=folder/'identity.json'
    if path.exists():
        if json.loads(path.read_text())!=identity:
            raise ValueError('This saved run uses different audio, settings or engine/model files. Start a new take; the saved run was kept.')
    else:
        tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(identity,indent=2));publish(tmp,path)
    return identity
