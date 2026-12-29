"""Qt state tests with synthetic completion/cancellation events; no training is simulated to a user."""
import json
import os
import sys
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QByteArray, QProcess, QTimer
from PySide6.QtWidgets import QApplication
from training_dialog import TrainingDialog


class ProcessFixture:
    def __init__(self, running=False):
        self.running = running
        self.terminated = False
    def readAllStandardOutput(self): return QByteArray()
    def deleteLater(self): pass
    def state(self): return QProcess.ProcessState.Running if self.running else QProcess.ProcessState.NotRunning
    def terminate(self): self.terminated = True
    def kill(self): self.running = False


class TrainingWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.output = Path(self.temp.name)
        models = self.output/'models'
        models.mkdir()
        for name in ['voice-test-v1.pth','voice-test-v1.index']:
            (models/name).write_bytes(b'UI fixture only')
        with patch('training_dialog.offline_check', return_value={}):
            self.dialog = TrainingDialog()
        self.dialog.output = self.output
        self.dialog.started = time.monotonic()
        self.events = []
        self.dialog.model_ready.connect(lambda *values: self.events.append(values))
        self.info = {'model': str(models/'voice-test-v1.pth'), 'index': str(models/'voice-test-v1.index'),
                     'training_batches': 5}

    def tearDown(self):
        self.dialog.process = None
        self.dialog.timer.stop()
        self.dialog.deleteLater()
        self.app.processEvents()
        self.temp.cleanup()

    def deliver(self, status):
        self.dialog.process = ProcessFixture()
        self.dialog.final_report = {'status': status, 'checkpoint': self.info, 'elapsed_seconds': 5}
        self.dialog.on_training_process_finished()

    def test_complete_selects_model_and_index_automatically(self):
        self.deliver('complete')
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.events[0][:2], (self.info['model'], self.info['index']))

    def test_cancel_does_not_replace_model_until_user_chooses_checkpoint(self):
        self.deliver('cancelled')
        self.assertEqual(self.events, [])
        self.dialog.use_checkpoint.click()
        self.assertEqual(len(self.events), 1)
        self.assertIn('partial test', self.events[0][2])

    def test_watchdog_requests_stop_at_limit(self):
        process = ProcessFixture(running=True)
        self.dialog.process = process
        self.dialog.started = time.monotonic() - 1501
        self.dialog.tick()
        self.assertTrue(process.terminated)
        self.assertTrue(self.dialog.timeout_requested)

    def test_slider_changes_watchdog_and_freezes_while_busy(self):
        self.dialog.duration.setValue(12)
        self.assertEqual(self.dialog.limit_seconds,3600)
        self.assertIn('12 training passes',self.dialog.budget_label.text())
        process=ProcessFixture(running=True);self.dialog.process=process
        self.dialog.started=time.monotonic()-1501
        self.dialog.tick();self.assertFalse(process.terminated)
        self.assertTrue(self.dialog.elapsed.text().endswith('/ 60:00'))
        self.dialog.set_busy(True);self.assertFalse(self.dialog.duration.isEnabled())
        self.dialog.started=time.monotonic()-3601
        self.dialog.tick();self.assertTrue(process.terminated)

    def test_long_result_displays_recorded_budget(self):
        self.dialog.process=ProcessFixture()
        self.dialog.final_report={'status':'complete','checkpoint':self.info,'limit_seconds':3600,'elapsed_seconds':1700}
        self.dialog.on_training_process_finished()
        self.assertEqual(self.dialog.elapsed.text(),'28:20 / 60:00')

    def test_real_process_exit_updates_modal_dialog(self):
        self.dialog.final_report = {'status': 'complete', 'checkpoint': self.info, 'elapsed_seconds': 5}
        process=QProcess(self.dialog)
        self.dialog.process=process
        process.finished.connect(self.dialog.on_training_process_finished)
        self.dialog.timer.start(5000)
        process.start(sys.executable,['-c','pass'])
        QTimer.singleShot(500,self.dialog.reject)
        self.dialog.exec()
        self.assertIsNone(self.dialog.process, 'Process completion never reached the dialog handler')
        self.assertFalse(self.dialog.timer.isActive())
        self.assertEqual(len(self.events),1)

    def test_timer_reconciles_missed_completion_and_freezes_elapsed(self):
        self.dialog.process=ProcessFixture()
        self.dialog.final_report={'status':'complete','checkpoint':self.info,'elapsed_seconds':884}
        self.dialog.started=time.monotonic()-4500
        self.dialog.timer.start(25)
        self.dialog.tick()
        self.assertIsNone(self.dialog.process)
        self.assertFalse(self.dialog.timer.isActive())
        self.assertEqual(self.dialog.elapsed.text(),'14:44 / 25:00')
        self.dialog.tick()
        self.assertEqual(self.dialog.elapsed.text(),'14:44 / 25:00')


if __name__ == '__main__':
    unittest.main()
