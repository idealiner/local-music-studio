"""Dispatch a native Windows model stage with explicit local/offline paths."""
import argparse
import os
from pathlib import Path
import runpy
import sys
from config import APP, RVC_ROOT, CPU_ENV, DEMUCS_REPO, tool
from windows_security import offline_check


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('kind', choices=['voice', 'cleanup', 'training'])
    parser.add_argument('job', type=Path)
    parser.add_argument('--minutes', type=int, default=25)
    parser.add_argument('--remaining', type=int, default=1500)
    parser.add_argument('--test-input', action='store_true')
    args = parser.parse_args()
    offline_check()
    job = args.job.resolve(strict=True)
    os.environ.update({'CUDA_VISIBLE_DEVICES': '', 'RVC_CUDA_GRAPH': '0', 'HF_HUB_OFFLINE': '1',
        'TRANSFORMERS_OFFLINE': '1', 'HF_HUB_DISABLE_TELEMETRY': '1', 'DO_NOT_TRACK': '1',
        'OMP_NUM_THREADS': '6', 'MKL_NUM_THREADS': '6', 'OPENBLAS_NUM_THREADS': '6',
        'NUMBA_CACHE_DIR': str(job / 'cache/numba'), 'XDG_CACHE_HOME': str(job / 'cache'),
        'LMS_JOB': str(job), 'LMS_RVC_ROOT': str(RVC_ROOT), 'LMS_DEMUCS_REPO': str(DEMUCS_REPO),
        'LMS_FFMPEG': tool('ffmpeg'), 'LMS_ENGINE_PYTHON': str(CPU_ENV / 'python.exe')})
    if args.kind == 'training':
        from training.budget import training_budget
        budget = training_budget(args.minutes)
        os.environ.update({'RVC_ROOT': str(RVC_ROOT), 'VOICE_RUN': str(job),
            'VOICE_TRAIN_MINUTES': str(budget['minutes']), 'VOICE_TRAIN_EPOCHS': str(budget['epochs']),
            'VOICE_PROCESSING_SECONDS': str(max(1, args.remaining - 4))})
        if args.test_input:
            os.environ['VOICE_TEST_INPUT'] = str(job / 'separate-test-input.wav')
        os.chdir(job / 'work')
        sys.path.insert(0, str(APP / 'training'))
        script = APP / 'training/pipeline.py'
    else:
        os.chdir(RVC_ROOT / 'rvc')
        script = APP / ('cleanup_engine.py' if args.kind == 'cleanup' else 'voice_engine.py')
    runpy.run_path(str(script), run_name='__main__')


if __name__ == '__main__':
    main()
