"""Bounded offline training controller, shared by the desktop and CLI."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
import time

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE.parent))
from config import RVC_ROOT, CPU_ENV, tool, engine_tool, ENGINE_PATH, BUNDLE_LIBS, IS_WINDOWS, worker_python, rvc_python, script_arguments
import worker

from training.budget import training_budget
LIMIT_SECONDS = 1500
BASE_HASHES = {
    'f0G32k.pth': '2332611297b8d88c7436de8f17ef5f07a2119353e962cd93cda5806d59a1133d',
    'f0D32k.pth': 'bd7134e7793674c85474d5145d2d982e3c5d8124fc7bb6c20f710ed65808fa8a',
}


def emit(**data):
    print(json.dumps(data), flush=True)


def checkpoint(out):
    """Accept only a finished atomic export with its matching integrity sidecar."""
    try:
        info = json.loads((out / 'models/model-info.json').read_text())
        model = out / 'models/voice-test-v1.pth'
        index = out / 'models/voice-test-v1.index'
        if info['training_batches'] <= 0 or info['version'] != 'v2' or info['f0'] != 1:
            return None
        if not model.is_file() or not index.is_file() or index.stat().st_size == 0:
            return None
        with model.open('rb') as stream:
            digest=hashlib.file_digest(stream, 'sha256').hexdigest()
        if digest != info['sha256']:
            return None
        return {**info, 'model': str(model), 'index': str(index)}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def copy_recording(source, destination, deadline):
    digest = hashlib.sha256()
    with source.open('rb') as src, destination.open('xb') as dest:
        while block := src.read(1024 * 1024):
            worker.check_deadline(deadline)
            dest.write(block)
            digest.update(block)
    return digest.hexdigest()


def training_command(out, remaining, test_input=False, minutes=25):
    budget=training_budget(minutes)
    remaining = max(1, int(remaining))
    if IS_WINDOWS:
        return [worker_python(),*script_arguments(CODE.parent/'windows_engine.py','training',out,'--minutes',budget['minutes'],'--remaining',remaining),*(['--test-input'] if test_input else [])]
    command = [tool('timeout'), '--signal=TERM', '--kill-after=2s', str(remaining),
        tool('bwrap'), '--unshare-net', '--unshare-pid', '--die-with-parent',
        '--ro-bind', '/', '/', '--proc', '/proc', '--dev', '/dev',
        '--tmpfs', '/tmp', '--tmpfs', '/home', '--tmpfs', '/root', '--tmpfs', '/run',
        '--tmpfs', '/mnt', '--tmpfs', '/media', '--dir', str(CODE),
        '--ro-bind', str(RVC_ROOT), str(RVC_ROOT), '--ro-bind', str(CPU_ENV), str(CPU_ENV)]
    for name in ['prepare.py', 'train_cpu.py', 'infer_model.py', 'pipeline.py','budget.py']:
        command += ['--ro-bind', str(CODE / name), str(CODE / name)]
    command += ['--bind', str(out), str(out), '--chdir', str(out / 'work'), '--clearenv',
        '--setenv', 'PATH', ENGINE_PATH, '--setenv', 'LANG', 'C.UTF-8', '--setenv', 'HOME', '/tmp',
        '--setenv','LD_LIBRARY_PATH',BUNDLE_LIBS,'--setenv','LMS_FFMPEG',engine_tool('ffmpeg'),
        '--setenv', 'RVC_ROOT', str(RVC_ROOT), '--setenv', 'VOICE_RUN', str(out),
        '--setenv','VOICE_TRAIN_MINUTES',str(budget['minutes']),
        '--setenv','VOICE_TRAIN_EPOCHS',str(budget['epochs']),
        '--setenv', 'VOICE_PROCESSING_SECONDS', str(max(1, remaining - 4)),
        '--setenv', 'CUDA_VISIBLE_DEVICES', '', '--setenv', 'RVC_CUDA_GRAPH', '0',
        '--setenv', 'HF_HUB_OFFLINE', '1', '--setenv', 'TRANSFORMERS_OFFLINE', '1',
        '--setenv', 'HF_HUB_DISABLE_TELEMETRY', '1', '--setenv', 'DO_NOT_TRACK', '1',
        '--setenv', 'OMP_NUM_THREADS', '6', '--setenv', 'MKL_NUM_THREADS', '6',
        '--setenv', 'OPENBLAS_NUM_THREADS', '6', '--setenv', 'NUMBA_CACHE_DIR', str(out / 'cache/numba'),
        '--setenv', 'XDG_CACHE_HOME', str(out / 'cache')]
    if test_input:
        command += ['--setenv', 'VOICE_TEST_INPUT', str(out / 'separate-test-input.wav')]
    return command + [engine_tool('prlimit'), '--as=19327352832', '--',
                      str(RVC_ROOT / 'venv/bin/python'), '-u', str(CODE / 'pipeline.py')]


def progress_snapshot(out):
    status = {'phase': 'Preparing voice features…', 'batches': 0, 'total_batches': 0, 'epochs_completed': 0}
    try:
        run = json.loads((out / 'run-report.json').read_text())
        stage = run.get('stage', '')
        status['phase'] = {'preparing_dataset': 'Selecting clips and extracting voice features…',
                           'training': 'Training your test voice…',
                           'testing_voice': 'Creating the listening comparison…'}.get(stage, status['phase'])
        dataset = out / 'dataset-report.json'
        if dataset.exists():
            status['total_batches'] = int(json.loads(dataset.read_text())['clips']) * int(run.get('training_epoch_target',5))
        training = out / 'training-progress.json'
        if training.exists():
            info = json.loads(training.read_text())
            status.update(batches=int(info['batches']), epochs_completed=int(info['epochs_completed']))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return status


def friendly_error(out, fallback):
    log = out / 'preparing_dataset.log'
    text = log.read_text(errors='replace')[-3000:] if log.exists() else ''
    if 'Not enough active audio' in text or 'Too few voiced clips' in text:
        return 'Not enough clear singing was found. Choose a longer recording with more solo singing.'
    return fallback


def run_training(source, out, name, test_input=None, minutes=25):
    budget=training_budget(minutes)
    started = time.monotonic()
    deadline = started + budget['limit_seconds']
    report = {'status': 'failed', 'name': name, 'limit_seconds': budget['limit_seconds'],'training_epoch_target':budget['epochs'],
              'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    created = False
    try:
        report['offline'] = worker.offline_check()
        worker.check_deadline(deadline)
        source = source.expanduser().resolve(strict=True)
        if not source.is_file():
            raise ValueError('Choose a local singing recording.')
        emit(event='progress', phase='Checking local training models…', elapsed_seconds=0)
        for filename, expected in BASE_HASHES.items():
            path = RVC_ROOT / 'models/pretrained_v2' / filename
            if not path.is_file() or worker.file_hash(path, deadline) != expected:
                raise ValueError(f'The local base model {filename} is missing or unverified. No download was attempted.')
        for path in [(CPU_ENV/'python.exe' if IS_WINDOWS else RVC_ROOT/'venv/bin/python'), RVC_ROOT / 'models/rmvpe.pt',
                     RVC_ROOT / 'rvc/assets/hubert_base/config.json', CPU_ENV]:
            if not path.exists():
                raise ValueError('The configured local voice-training runtime is incomplete. See the setup guide.')
        out = out.expanduser().resolve()
        out.mkdir(mode=0o700, parents=True, exist_ok=False)
        created = True
        for folder in ['work', 'models', 'cache']:
            (out / folder).mkdir(mode=0o700)
        emit(event='progress', phase='Making a private training copy…', elapsed_seconds=time.monotonic() - started)
        source_hash = copy_recording(source, out / 'source-input.wav', deadline)
        worker.write_json(out / 'source-manifest.json', {'source_path': str(source), 'source_sha256': source_hash,
            'name': name, 'processing_limit_seconds': budget['limit_seconds'], 'training_epoch_target': budget['epochs']})
        if test_input:
            copy_recording(test_input.expanduser().resolve(strict=True), out / 'separate-test-input.wav', deadline)
        last = [0]
        def tick():
            if time.monotonic() - last[0] >= 1:
                emit(event='progress', **progress_snapshot(out), elapsed_seconds=time.monotonic() - started)
                last[0] = time.monotonic()
        with (out / 'pipeline.log').open('w') as log:
            worker.run_command(training_command(out, deadline - time.monotonic(), bool(test_input),minutes), log, deadline, tick)
        info = checkpoint(out)
        if not info:
            raise RuntimeError('Training stopped without a verified test-model export.')
        report.update(status='complete', checkpoint=info,
                      original_unchanged=worker.file_hash(source, deadline) == source_hash)
        report.update(progress_snapshot(out))
        worker.write_json(out / 'models/voice-profile.json', {'name': name, **info})
    except InterruptedError:
        report.update(status='cancelled', message='Training cancelled. Any saved checkpoint remains private.')
    except TimeoutError:
        report.update(status='timed_out', message=f"The {minutes}-minute limit was reached. Training has stopped.")
    except Exception as error:
        report['message'] = friendly_error(out, str(error)) if created else str(error)
    finally:
        report['elapsed_seconds'] = time.monotonic() - started
        if created:
            info = checkpoint(out)
            if info:
                report['checkpoint'] = info
            worker.write_json(out / 'ui-training-report.json', report)
        emit(event='finished', report=report)
    return 0 if report['status'] == 'complete' else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audio', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--test-input', type=Path)
    parser.add_argument('--name', default='My voice test')
    parser.add_argument('--minutes',type=int,default=25,help='Hard processing budget: 10–120 minutes in steps of 5')
    parser.add_argument('--isolated', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:training_budget(args.minutes)
    except ValueError as error:parser.error(str(error))
    os.umask(0o077)
    if not args.isolated and not IS_WINDOWS:
        command = [tool('bwrap'), '--unshare-net', '--die-with-parent', '--bind', '/', '/',
                   '--dev', '/dev', '--proc', '/proc', sys.executable, str(Path(__file__).resolve()),
                   '--isolated', *sys.argv[1:]]
        os.execv(command[0], command)
    worker.cancelled = False
    signal.signal(signal.SIGTERM, worker.stop_handler)
    signal.signal(signal.SIGINT, worker.stop_handler)
    if not IS_WINDOWS:ctypes.CDLL(None).prctl(1, signal.SIGTERM)
    return run_training(args.audio, args.output, args.name.strip()[:80] or 'My voice test', args.test_input,args.minutes)


if __name__ == '__main__':
    raise SystemExit(main())
