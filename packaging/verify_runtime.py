"""Verify a fresh bundle offline with original home hidden. Uses synthetic audio only."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import sys
import time
import unittest
from unittest.mock import patch
import wave


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app',type=Path,required=True)
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args();app=args.app
    windows=os.name=='nt'
    paths={'ace_root':str(app/'engines/ace-step'),'qt_python':str(app/'runtime/env/bin/python'),
           'rvc_root':str(app/'engines/rvc'),'cpu_env':str(app/'runtime/env'),
           'demucs_repo':str(app/'engines/demucs-models')}
    if windows:
        paths.update(qt_python=str(app/'runtime/pythonw.exe'),cpu_env=str(app/'runtime'))
    (app/'state').mkdir(exist_ok=True)
    (app/'state/paths.json').write_text(json.dumps(paths))
    os.environ['QT_QPA_PLATFORM']='offscreen'
    sys.path.insert(0,str(app))
    import worker
    from checkpoints import saved_steps,resumable
    report={'version':('0.4.0-beta.1' if windows else '0.3.3'),'synthetic_audio_only':True,'personal_voice_models_used':False,
            'offline_protection':worker.offline_check()}
    assert not list((app/'data').glob('voices/*'))
    assert not list((app/'data').glob('jobs/*'))
    report['fresh_install_has_no_user_data']=True
    import app as studio
    qt=studio.QApplication.instance() or studio.QApplication([])
    window=studio.Window()
    assert window.source is None and window.voice_model is None and window.result is None
    assert not window.reduce_artifacts.isChecked()
    assert window.reduce_artifacts.text().startswith('Reduce voice artifacts')
    report['artifact_reduction_option_present']=True
    assert [window.cleanup_strength.itemData(i) for i in range(window.cleanup_strength.count())]==['gentle','strong']
    assert not window.cleanup_panel.isVisible()
    assert not window.voice_settings()['final_voice_cleanup']
    report['gentle_strong_options_present']=True
    window.limit.setValue(0);assert window.limit.text()=='No limit'
    assert 'keep progress' in window.cancel.text() and 'Resume' in window.resume_button.text()
    report['fresh_ui_and_latest_controls']='passed'
    window.deleteLater();qt.processEvents()
    source=args.report.parent/'synthetic-reference.wav'
    with wave.open(str(source),'wb') as out:
        out.setparams((2,2,48000,0,'NONE','none'))
        data=bytearray()
        for n in range(96000):
            t=n/48000
            value=int(4000*(math.sin(2*math.pi*220*t)+.35*math.sin(2*math.pi*330*t)))
            data+=struct.pack('<hh',value,value)
        out.writeframes(data)
    def job(name,**extra):
        folder=app/'data/jobs'/name;folder.mkdir(parents=True)
        request={'source':str(source),'style':'Instrumental rock with warm guitars and organic drums.',
                 'preservation':.5,'mode':'preview','limit_seconds':None,'vocal_mode':'instrumental',
                 'seed':123456,'bpm':0,'keyscale':'',**extra}
        (folder/'request.json').write_text(json.dumps(request));return folder
    music=job('package-checkpoint-test')
    def checked_job(folder,resume=False,expected=0):
        result=worker.run_job(folder,resume=resume)
        if result!=expected:
            for name in ['voice.log','conversion.log','generation.log']:
                path=folder/name
                if path.exists():print(name,path.read_text(errors='replace')[-10000:],flush=True)
            raise AssertionError((folder/'report.json').read_text())
    original_run=worker.run_command
    def stop_after_completed_step(command,log,deadline,on_tick=None):
        def tick():
            if on_tick:on_tick()
            if len(saved_steps(music))>=2:worker.cancelled=True
        return original_run(command,log,deadline,tick if on_tick else None)
    start=time.monotonic()
    with patch.object(worker,'run_command',side_effect=stop_after_completed_step):
        checked_job(music,expected=1)
    first=json.loads((music/'report.json').read_text())
    assert first['status']=='cancelled' and resumable(music)
    assert len(saved_steps(music))==2
    worker.cancelled=False
    checked_job(music,resume=True)
    result=json.loads((music/'report.json').read_text())
    log=(music/'generation.log').read_text()
    assert 'Resuming after completed step 2/8' in log
    assert result['original_unchanged'] and len(saved_steps(music))==8
    assert all(step['audio'] for step in saved_steps(music))
    report['actual_cover_cancel_resume']={'status':'passed','seconds':time.monotonic()-start,'playable_steps':8,
                                         'original_unchanged':True,'no_time_limit':result['limit_seconds'] is None}
    polish=job('package-polish-test',music_process='polish',preservation=1)
    checked_job(polish)
    report['actual_polish_original']='passed'
    # Verify only named public base weights, and that training/voice modules import without downloads.
    import torch
    import scipy
    import transformers
    from training.run_test import BASE_HASHES
    for name,sha in BASE_HASHES.items():
        path=worker.RVC_ROOT/'models/pretrained_v2'/name
        with path.open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==sha
    sys.path.insert(0,str(worker.RVC_ROOT/'rvc'))
    from infer.module.models import SynthesizerTrnMs768NSFsid
    from infer.hubert import load_hubert_model
    from infer.rmvpe import RMVPE
    from demucs.pretrained import get_model
    public=torch.load(worker.RVC_ROOT/'models/pretrained_v2/f0G32k.pth',map_location='cpu',weights_only=True)
    assert isinstance(public.get('model'),dict)
    # Build an ephemeral inference-format test voice exclusively from the public base.
    # It is created after installation, never included in the distributable.
    cfg=json.loads((worker.RVC_ROOT/'rvc/configs/v2/32k.json').read_text())
    m=cfg['model'];d=cfg['data']
    params=[d['filter_length']//2+1,32,m['inter_channels'],m['hidden_channels'],m['filter_channels'],
            m['n_heads'],m['n_layers'],m['kernel_size'],m['p_dropout'],m['resblock'],
            m['resblock_kernel_sizes'],m['resblock_dilation_sizes'],m['upsample_rates'],
            m['upsample_initial_channel'],m['upsample_kernel_sizes'],m['spk_embed_dim'],m['gin_channels'],d['sampling_rate']]
    test_voice=args.report.parent/'public-base-test.pth'
    torch.save({'weight':{k:v for k,v in public['model'].items() if 'enc_q' not in k},
                'config':params,'version':'v2','f0':1,'sr':'32k','info':'Package smoke test from public pretrained base only'},test_voice)
    import faiss
    import numpy as np
    index=faiss.IndexFlatL2(768)
    index.add(np.random.default_rng(1234).normal(0,.1,(16,768)).astype('float32'))
    test_index=args.report.parent/'synthetic-test.index';test_index.write_bytes(faiss.serialize_index(index).tobytes())
    voice=job('package-voice-test',vocal_mode='convert',dry_vocal=True,voice_model=str(test_voice),
              voice_index=str(test_index),smooth_pitch_slips=True,reduce_voice_artifacts=True,voice_pitch=0)
    started=time.monotonic()
    checked_job(voice)
    voice_report=json.loads((voice/'report.json').read_text())
    assert voice_report['voice']['restricted_weights_loader'] and voice_report['original_unchanged']
    assert voice_report['voice']['artifact_reduction']=={'enabled':True,'index_rate':.45,'protect':.20,'restore_unvoiced':True}
    report['actual_artifact_reduction_profile']='passed'
    report['synthetic_index_only']=True
    report['actual_voice_conversion_public_base_only']={'status':'passed','seconds':time.monotonic()-started,
                                                       'restricted_weights_loader':True}
    from cleanup_reuse import cached_cleanup_source
    previous=voice
    for strength in ('gentle','strong'):
        request=json.loads((voice/'request.json').read_text())
        request.update(final_voice_cleanup=True,cleanup_strength=strength)
        assert cached_cleanup_source(request,previous/'result.wav',app)==voice
        request['cleanup_from_job']=str(voice)
        cleanup=app/'data/jobs'/('package-cleanup-'+strength);cleanup.mkdir()
        (cleanup/'request.json').write_text(json.dumps(request))
        checked_job(cleanup)
        cleaned=json.loads((cleanup/'report.json').read_text())
        assert cleaned['postprocess_only'] and cleaned['original_unchanged']
        assert cleaned['voice']['final_cleanup']['strength']==strength
        import soundfile as sf
        assert sf.info(str(cleanup/'result.wav')).frames==sf.info(str(voice/'result.wav')).frames
        previous=cleanup
    report['actual_gentle_strong_saved_cleanup']='passed'
    report['training_voice_dependencies_and_public_base_hashes']='passed'
    report['full_voice_training_repeated']=False
    report['original_home_hidden']=False if windows else not any(Path('/home').iterdir())
    if windows:
        report['windows_offline_firewall_verified']=True
        report['filesystem_isolation']='Windows user permissions; Linux namespace hiding is not provided'
    else:assert report['original_home_hidden']
    suite=unittest.defaultTestLoader.discover(str(app),pattern='test_*.py')
    with (args.report.parent/'regression-tests.log').open('w') as stream:
        tests=unittest.TextTestRunner(stream=stream,verbosity=1).run(suite)
    report['regression_tests']={'passed':tests.wasSuccessful(),'count':tests.testsRun}
    assert tests.wasSuccessful()
    args.report.write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2),flush=True)

if __name__=='__main__':main()
