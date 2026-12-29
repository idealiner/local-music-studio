"""Controller tests use tiny synthetic assets and a simulated engine, not model training."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from training import run_test as training
import worker


class TrainingController(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.backend = self.root / 'backend'
        self.cpu = self.root / 'cpu'
        self.cpu.mkdir()
        if training.IS_WINDOWS:(self.cpu/'python.exe').touch()
        self.source = self.root / 'my recording.wav'
        self.source.write_bytes(b'private synthetic recording')
        self.out = self.root / 'voice-output'
        self.hashes = {}
        for name in ['f0G32k.pth', 'f0D32k.pth']:
            path = self.backend / 'models/pretrained_v2' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())
            self.hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        for name in ['venv/bin/python', 'models/rmvpe.pt', 'rvc/assets/hubert_base/config.json']:
            path = self.backend / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        worker.cancelled = False
        self.stack = contextlib.ExitStack()
        self.stack.enter_context(patch.object(training, 'RVC_ROOT', self.backend))
        self.stack.enter_context(patch.object(training, 'CPU_ENV', self.cpu))
        self.stack.enter_context(patch.object(training, 'BASE_HASHES', self.hashes))
        self.stack.enter_context(patch.object(worker, 'offline_check', return_value={'interfaces': [[1,'lo']], 'outbound_connect_errno': 101}))

    def tearDown(self):
        self.stack.close()
        self.temp.cleanup()
        worker.cancelled = False

    def export_fixture(self):
        # An integrity fixture for controller/UI logic; never presented as trained audio.
        model = self.out / 'models/voice-test-v1.pth'
        model.write_bytes(b'synthetic model fixture')
        (model.parent / 'voice-test-v1.index').write_bytes(b'synthetic index')
        info = {'training_batches': 5, 'version': 'v2', 'f0': 1,
                'sha256': hashlib.sha256(model.read_bytes()).hexdigest()}
        (model.parent / 'model-info.json').write_text(json.dumps(info))
        (self.out / 'dataset-report.json').write_text(json.dumps({'clips': 1}))
        (self.out / 'run-report.json').write_text(json.dumps({'stage': 'training'}))
        (self.out / 'training-progress.json').write_text(json.dumps({'batches': 5, 'epochs_completed': 5}))

    def run_controller(self, engine):
        with patch.object(worker, 'run_command', side_effect=engine), contextlib.redirect_stdout(io.StringIO()):
            return training.run_training(self.source, self.out, 'My test voice')

    def test_success_report_and_private_files(self):
        original = self.source.read_bytes()
        self.assertEqual(self.run_controller(lambda *_: self.export_fixture()), 0)
        report = json.loads((self.out/'ui-training-report.json').read_text())
        self.assertEqual(report['status'], 'complete')
        self.assertEqual(report['checkpoint']['training_batches'], 5)
        self.assertTrue(report['original_unchanged'])
        self.assertEqual(self.source.read_bytes(), original)
        if os.name != 'nt':
            self.assertEqual(self.out.stat().st_mode & 0o777, 0o700)

    def test_cancel_keeps_verified_checkpoint_without_marking_complete(self):
        def engine(*_):
            self.export_fixture()
            raise InterruptedError()
        self.assertEqual(self.run_controller(engine), 1)
        report = json.loads((self.out/'ui-training-report.json').read_text())
        self.assertEqual(report['status'], 'cancelled')
        self.assertIn('checkpoint', report)

    def test_deadline_is_reported(self):
        self.assertEqual(self.run_controller(lambda *_: (_ for _ in ()).throw(TimeoutError())), 1)
        report = json.loads((self.out/'ui-training-report.json').read_text())
        self.assertEqual(report['status'], 'timed_out')
        self.assertEqual(report['limit_seconds'], 1500)

    def test_longer_budget_changes_passes_and_worker_deadline(self):
        commands=[]
        def engine(command,*_):
            commands.append(command);self.export_fixture()
        with patch.object(worker,'run_command',side_effect=engine),contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(training.run_training(self.source,self.out,'Longer test',minutes=60),0)
        report=json.loads((self.out/'ui-training-report.json').read_text())
        self.assertEqual(report['limit_seconds'],3600)
        self.assertEqual(report['training_epoch_target'],12)
        command=commands[0]
        if training.IS_WINDOWS:
            self.assertEqual(command[command.index('--minutes')+1],'60')
            self.assertGreater(int(command[command.index('--remaining')+1]),3500)
        else:
            self.assertEqual(command[command.index('VOICE_TRAIN_EPOCHS')+1],'12')
            self.assertEqual(command[command.index('VOICE_TRAIN_MINUTES')+1],'60')
            self.assertGreater(int(command[command.index('VOICE_PROCESSING_SECONDS')+1]),3500)
        source=json.loads((self.out/'source-manifest.json').read_text())
        self.assertEqual(source['training_epoch_target'],12)

    def test_custom_timeout_and_invalid_budgets(self):
        with patch.object(worker,'run_command',side_effect=TimeoutError()),contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(training.run_training(self.source,self.out,'Longer test',minutes=60),1)
        report=json.loads((self.out/'ui-training-report.json').read_text())
        self.assertEqual(report['limit_seconds'],3600)
        self.assertIn('60-minute',report['message'])
        for value in [0,9,26,125,True]:
            with self.assertRaises(ValueError):training.training_budget(value)

    def test_existing_output_is_not_overwritten(self):
        self.out.mkdir()
        marker = self.out/'keep-this.txt'
        marker.write_text('keep')
        self.assertEqual(self.run_controller(lambda *_: self.fail('engine must not start')), 1)
        self.assertEqual(marker.read_text(), 'keep')
        self.assertFalse((self.out/'ui-training-report.json').exists())

    def test_tampered_checkpoint_is_rejected(self):
        (self.out/'models').mkdir(parents=True)
        self.export_fixture()
        self.assertIsNotNone(training.checkpoint(self.out))
        (self.out/'models/voice-test-v1.pth').write_bytes(b'changed')
        self.assertIsNone(training.checkpoint(self.out))


if __name__ == '__main__':
    unittest.main()
