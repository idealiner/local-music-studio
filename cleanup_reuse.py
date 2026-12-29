"""Use retained vocal audio for an optional fast finishing pass; no model inference."""
import json
from pathlib import Path
import shutil
import time

CACHE_FILES=('original.wav','result.wav','converted-vocals.wav','guide-vocals.wav','pitch-tracks.npz')
COMPARE={'source':'','style':'','preservation':.5,'mode':'preview','start_seconds':0,
         'vocal_mode':'instrumental','lyrics':'','voice_model':'','voice_index':'',
         'voice_pitch':0,'dry_vocal':False,'smooth_pitch_slips':False,'reduce_voice_artifacts':False,
         'seed':20261114,'bpm':0,'keyscale':''}


def cached_cleanup_source(request,result,app):
    if not request.get('final_voice_cleanup') or not result:return None
    result=Path(result).resolve();base=result.parent
    if result.name!='result.wav' or not base.is_relative_to((Path(app)/'data/jobs').resolve()):return None
    try:
        visited=set()
        while True:
            if base in visited or len(visited)>=8:return None
            visited.add(base)
            if not base.is_relative_to((Path(app)/'data/jobs').resolve()):return None
            old=json.loads((base/'request.json').read_text());report=json.loads((base/'report.json').read_text())
            if report.get('status')!='complete':return None
            if not old.get('final_voice_cleanup'):break
            if not report.get('postprocess_only'):
                # Older releases cleaned during synthesis. Their raw stems
                # allow a fresh finishing pass without stacking the old effect.
                if (base/'backing.wav').is_file():break
                return None
            if not report.get('reused_conversion'):return None
            base=Path(report['reused_conversion']).resolve()

        if old.get('vocal_mode') not in ('convert','my_voice'):return None
        if not all((base/name).is_file() for name in CACHE_FILES):return None
        if old.get('voice_index') and not (base/'voice.index').is_file():return None
        if any(request.get(key,default)!=old.get(key,default) for key,default in COMPARE.items()):return None
        return base
    except (OSError,ValueError):return None


def run_saved_cleanup(job,controller):
    c=controller;started=time.monotonic()
    report={'status':'failed','postprocess_only':True,'started_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'address_space_limit_gib':18}
    try:
        report['offline_protection']=c.offline_check()
        request=json.loads((job/'request.json').read_text())
        source,_,_,_,limit=c.validate_request(request);deadline=started+limit if limit is not None else None
        report['limit_seconds']=limit
        base=Path(request['cleanup_from_job']).resolve(strict=True)
        if cached_cleanup_source(request,base/'result.wav',c.APP)!=base:
            raise ValueError('The saved voice/settings no longer match. Choose a new conversion instead.')
        old=json.loads((base/'report.json').read_text())
        report['source_sha256_before']=c.file_hash(source,deadline)
        if report['source_sha256_before']!=old['source_sha256_before']:
            raise ValueError('The input recording has changed. Make a new conversion first.')
        if c.file_hash(Path(request['voice_model']),deadline)!=old['voice']['voice_model_sha256']:
            raise ValueError('The selected voice model has changed. Make a new conversion first.')
        if request.get('voice_index') and c.file_hash(Path(request['voice_index']),deadline)!=c.file_hash(base/'voice.index',deadline):
            raise ValueError('The selected voice index has changed. Make a new conversion first.')
        if c.file_hash(base/'result.wav',deadline)!=old['output_sha256']:
            raise ValueError('The saved result has changed; the finishing pass was stopped.')
        shutil.copyfile(base/'original.wav',job/'original.wav');(job/'cache').mkdir(exist_ok=True)
        report.update(status='running',vocal_mode=request['vocal_mode'],input_duration_seconds=old['input_duration_seconds'],music_process='cover')
        c.write_json(job/'report.json',report);c.emit(phase='Final cleanup · using the saved vocal, without rerendering…')
        command=c.voice_command(job)
        if getattr(c,'IS_WINDOWS',False):
            import os
            os.environ['LMS_CLEANUP_SOURCE']=str(base)
            command[command.index('voice')]='cleanup'
        else:
            command[command.index(str(c.APP/'voice_engine.py'))]=str(c.APP/'cleanup_engine.py')
            at=command.index('--chdir');command[at:at]=['--ro-bind',str(base),'/tmp/cleanup-source']
        with (job/'voice.log').open('w') as log:c.run_command(command,log,deadline)
        output=job/'production-voiced.wav';report['audio']=c.validate_audio(output,old['input_duration_seconds'])
        report['voice']=json.loads((job/'voice-report.json').read_text());output.rename(job/'result.wav')
        report['output_sha256']=c.file_hash(job/'result.wav',deadline)
        report['original_unchanged']=c.file_hash(source,deadline)==report['source_sha256_before']
        report.update(status='complete',reused_conversion=str(base))
    except InterruptedError as error:report.update(status='cancelled',message=str(error))
    except TimeoutError as error:report.update(status='timed_out',message=str(error))
    except Exception as error:report.update(status='failed',message=str(error))
    finally:
        report['elapsed_seconds']=time.monotonic()-started
        c.write_json(job/'report.json',report);c.emit(finished=True,report=report)
    return 0 if report['status']=='complete' else 1
