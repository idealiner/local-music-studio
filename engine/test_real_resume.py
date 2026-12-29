"""Bounded offline regression: real source-tile and diffusion-step continuation."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import worker
from checkpoints import prepare_checkpoints,saved_steps


def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    args=parser.parse_args()
    protection=worker.offline_check()
    root=worker.APP/'data/jobs'/time.strftime('checkpoint-verification-%Y%m%d-%H%M%S')
    root.mkdir(parents=True,mode=0o700)
    production={'caption':'Instrumental alternative rock, distorted guitars and organic drums.',
                'lyrics':'[Instrumental]','duration':2,'seed':123456,'batch_size':1,
                'inference_steps':8,'audio_cover_strength':0.5,'bpm':0,'keyscale':''}
    results={'offline_protection':protection,'source_unchanged_sha256_before':digest(args.source),'runs':[]}
    for name in ('resumed','uninterrupted'):
        job=root/name;job.mkdir()
        subprocess.run([worker.tool('ffmpeg'),'-nostdin','-v','error','-y','-i',str(args.source),'-t','2',
                        '-ar','48000','-ac','2','-c:a','pcm_s16le',str(job/'original.wav')],check=True,timeout=30)
        (job/'production.json').write_text(json.dumps(production))
        (job/'request.json').write_text(json.dumps({'source':str(args.source),'style':production['caption'],
            'preservation':.5,'mode':'preview','limit_seconds':None}))
        prepare_checkpoints(job,production,[worker.BASE/'models'/n for n in worker.MODELS],
                            worker.BASE/'native/checkpoint-engine/ace-synth',digest)
        def run(label,env=None,no_checkpoint=False):
            cmd=worker.native_command(job)
            at=cmd.index('--setenv',cmd.index('--clearenv'))
            if no_checkpoint:
                i=cmd.index('LMS_CHECKPOINT_DIR');del cmd[i-1:i+2]
            if env:
                at=cmd.index('--setenv',cmd.index('--clearenv'))
                cmd[at:at]=['--setenv',env[0],env[1]]
            cmd+=['--vae-chunk','32','--vae-overlap','8']
            start=time.monotonic()
            with (job/f'{label}.log').open('w') as log:
                value=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=240)
            results['runs'].append({'run':label,'returncode':value.returncode,'seconds':time.monotonic()-start})
            print(json.dumps(results['runs'][-1]),flush=True)
            return value.returncode,(job/f'{label}.log').read_text()
        if name=='resumed':
            code,log=run('stopped-after-reference-tile',('LMS_STOP_AFTER_TILE','1'))
            assert code!=0 and (job/'checkpoints/reference-tile-0.bin').is_file()
            code,log=run('stopped-after-step-3',('LMS_STOP_AFTER_STEP','3'))
            assert code!=0 and '[Checkpoint] Reused reference tile 1/' in log
            assert [s['step'] for s in saved_steps(job)]==[1,2,3]
            assert all(s['audio'] for s in saved_steps(job))
            code,log=run('resumed-to-completion')
            assert code==0 and 'Resuming after completed step 3/8' in log and 'Reused encoded reference' in log
        else:
            code,log=run('uninterrupted',no_checkpoint=True)
            assert code==0
    first=root/'resumed/production0.wav';second=root/'uninterrupted/production0.wav'
    results.update(result_sha256=digest(first),uninterrupted_sha256=digest(second),
        byte_identical=digest(first)==digest(second),saved_playable_steps=len(saved_steps(root/'resumed')),
        source_unchanged=digest(args.source)==results['source_unchanged_sha256_before'])
    assert results['byte_identical'] and results['source_unchanged'],results
    (root/'verification.json').write_text(json.dumps(results,indent=2))
    print(json.dumps({'verification':str(root/'verification.json'),**results},indent=2),flush=True)

if __name__=='__main__':main()
