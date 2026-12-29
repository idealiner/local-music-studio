"""Exercise real CPU training on synthetic harmonic audio, never a person's voice."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
import soundfile as sf

parser = argparse.ArgumentParser()
parser.add_argument('--app', type=Path, required=True)
parser.add_argument('--report', type=Path, required=True)
args = parser.parse_args()
sys.path.insert(0, str(args.app))
from training.run_test import run_training, checkpoint
from windows_security import offline_check
offline_check()
sr = 32000
t = np.arange(sr * 60, dtype=np.float64) / sr
phase = 2 * np.pi * (170 * t + 4 * np.sin(2 * np.pi * .35 * t))
audio = sum((.12 / k) * np.sin(k * phase) for k in range(1, 7))
audio *= (.8 + .2 * np.sin(2 * np.pi * 1.3 * t))
source = args.report.parent / 'synthetic-training.wav'
sf.write(str(source), audio.astype('float32'), sr, subtype='PCM_16')
out = args.report.parent / 'synthetic-training-result'
status = run_training(source, out, 'Synthetic verification only', minutes=10)
report = json.loads((out / 'ui-training-report.json').read_text())
if status != 0 or report['status'] != 'complete':
    for name in ['preparing_dataset.log', 'training.log', 'pipeline.log']:
        path = out / name
        if path.exists():
            print(name, path.read_text(errors='replace')[-7000:])
    raise RuntimeError('Native Windows training did not complete: ' + str(report))
info = checkpoint(out)
assert info and info['training_batches'] > 0
result = {'status': 'passed', 'input': 'synthetic harmonics only',
          'training_batches': info['training_batches'], 'model_integrity': 'passed',
          'elapsed_seconds': report['elapsed_seconds'], 'personal_voice_used': False}
args.report.write_text(json.dumps(result, indent=2))
print(json.dumps(result, indent=2))
