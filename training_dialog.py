from config import IS_WINDOWS, worker_python, script_arguments
import sys
"""Native, offline-only UI for the shared bounded training controller."""
import json
from pathlib import Path
import re
import time
import uuid

from PySide6.QtCore import QProcess, QTimer, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QProgressBar, QPushButton, QSlider, QVBoxLayout)
from config import APP, RVC_ROOT
from worker import offline_check
from training.budget import training_budget


def text_label(text):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def clock(seconds):
    seconds = max(0, int(seconds))
    return f'{seconds // 60:02d}:{seconds % 60:02d}'


class TrainingDialog(QDialog):
    model_ready = Signal(str, str, str)
    limit_seconds = 1500

    def __init__(self, parent=None):
        super().__init__(parent)
        offline_check()
        self.setWindowTitle('Train my voice · Offline')
        self.resize(660, 600)
        self.recording = None
        self.output = None
        self.process = None
        self.final_report = None
        self.buffer = b''
        self.started = 0
        self.timeout_requested = False
        self.applied = False
        self.sample = RVC_ROOT / 'results/input_12s.wav'
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23, 20, 23, 20)
        layout.setSpacing(13)
        heading = text_label('Train my voice')
        heading.setObjectName('title')
        layout.addWidget(heading)
        protection = text_label('●  Offline protection active')
        protection.setObjectName('offline')
        layout.addWidget(protection)
        layout.addWidget(text_label('Use clean solo singing. The app selects up to 90 seconds. More time allows more passes, '
            'but does not guarantee better quality. Existing models are kept; each run creates a new model.'))
        self.budget_label=text_label('')
        layout.addWidget(self.budget_label)
        self.duration=QSlider(Qt.Orientation.Horizontal)
        self.duration.setRange(2,24)
        self.duration.setValue(5)
        self.duration.setAccessibleName('Maximum voice training time, in five-minute steps')
        self.duration.setToolTip('10–120 minutes. Includes preparation, training and the optional listening comparison. Can finish earlier.')
        self.duration.valueChanged.connect(self.update_budget)
        layout.addWidget(self.duration)
        self.update_budget()
        self.saved_jobs=QComboBox()
        self.saved_jobs.setAccessibleName('Completed voice training results')
        self.saved_jobs.activated.connect(self.choose_saved_result)
        layout.addWidget(self.saved_jobs)
        row = QHBoxLayout()
        row.addWidget(text_label('Voice name'))
        self.name = QLineEdit('My voice test')
        self.name.setMaxLength(80)
        self.name.setAccessibleName('New voice model name')
        row.addWidget(self.name, 1)
        layout.addLayout(row)
        self.refresh_saved_results()
        self.recording_label = text_label('Choose your singing recording. Use one voice with no backing music or effects.')
        layout.addWidget(self.recording_label)
        self.choose_recording_button = QPushButton('Choose my recording…')
        self.choose_recording_button.clicked.connect(self.choose_recording)
        layout.addWidget(self.choose_recording_button)
        self.make_test = QCheckBox('Create a short listening comparison after training')
        self.make_test.setChecked(self.sample.is_file())
        layout.addWidget(self.make_test)
        row = QHBoxLayout()
        self.sample_label = text_label('Local public sung-vowel sample' if self.sample.is_file() else 'Optional: choose a separate singing performance')
        self.choose_sample_button = QPushButton('Choose test sample…')
        self.choose_sample_button.clicked.connect(self.choose_sample)
        self.choose_sample_button.setEnabled(self.make_test.isChecked())
        self.make_test.toggled.connect(self.choose_sample_button.setEnabled)
        row.addWidget(self.sample_label, 1)
        row.addWidget(self.choose_sample_button)
        layout.addLayout(row)
        self.status = text_label('Your recording, models and results will stay in a private local folder.')
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        layout.addWidget(self.progress)
        self.elapsed = text_label('00:00 / 25:00')
        layout.addWidget(self.elapsed)
        row = QHBoxLayout()
        self.start_button = QPushButton('Start offline training')
        self.start_button.setObjectName('primary')
        self.start_button.clicked.connect(self.start_training)
        self.cancel_button = QPushButton('Cancel training')
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(lambda: self.cancel_training())
        row.addWidget(self.start_button, 1)
        row.addWidget(self.cancel_button)
        layout.addLayout(row)
        row = QHBoxLayout()
        self.play_before = QPushButton('▶ Test input')
        self.play_after = QPushButton('▶ My test voice')
        self.stop_audio = QPushButton('Stop audio')
        self.play_before.clicked.connect(lambda: self.play('listen-source.wav'))
        self.play_after.clicked.connect(lambda: self.play('listen-test-model.wav'))
        self.stop_audio.clicked.connect(self.stop_playback)
        for button in [self.play_before, self.play_after, self.stop_audio]:
            button.setEnabled(False)
            row.addWidget(button)
        layout.addLayout(row)
        self.use_checkpoint = QPushButton('Use saved test checkpoint')
        self.use_checkpoint.setVisible(False)
        self.use_checkpoint.clicked.connect(lambda: self.apply_checkpoint(True))
        layout.addWidget(self.use_checkpoint)
        layout.addStretch()
        self.details_button = QPushButton('Processing details…')
        self.details_button.clicked.connect(self.show_details)
        self.details_button.setEnabled(False)
        self.close_button = QPushButton('Close')
        self.close_button.clicked.connect(self.close)
        row = QHBoxLayout()
        row.addWidget(self.details_button)
        row.addStretch()
        row.addWidget(self.close_button)
        layout.addLayout(row)

    def update_budget(self, *_):
        budget=training_budget(self.duration.value()*5)
        self.limit_seconds=budget['limit_seconds']
        self.budget_label.setText(f"Maximum time: {budget['minutes']} minutes · up to {budget['epochs']} training passes")
        if hasattr(self,'elapsed') and not self.active():self.elapsed.setText(f'00:00 / {clock(self.limit_seconds)}')

    def active(self):
        return self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning

    def refresh_saved_results(self):
        selected=str(self.output) if self.output else None
        self.saved_jobs.clear()
        self.saved_jobs.addItem('Saved training results…',None)
        for path in sorted((APP/'data/voices').glob('*/ui-training-report.json'),reverse=True)[:100]:
            try:
                report=json.loads(path.read_text())
                if report.get('status')!='complete':continue
                self.saved_jobs.addItem(report.get('name','Voice test')+' · '+report.get('started_utc','')[:16].replace('T',' ')+' UTC',str(path.parent))
                if str(path.parent)==selected:self.saved_jobs.setCurrentIndex(self.saved_jobs.count()-1)
            except (OSError,ValueError):
                continue

    def choose_saved_result(self,index):
        value=self.saved_jobs.itemData(index)
        if value:self.restore_completed_result(Path(value))

    def restore_completed_result(self,out):
        if self.active():return False
        try:
            out=Path(out).resolve(strict=True)
            if not out.is_relative_to((APP/'data/voices').resolve()):
                raise ValueError('Choose a saved training result from this app.')
            report=json.loads((out/'ui-training-report.json').read_text())
            if report.get('status')!='complete':raise ValueError('This training job is not complete.')
            from training.run_test import checkpoint
            info=checkpoint(out)
            if not info:raise ValueError('The saved checkpoint did not pass its integrity check.')
            report['checkpoint']=info
            self.output=out
            self.final_report=report
            minutes=int(report.get('limit_seconds',1500))//60
            self.duration.setValue(max(2,min(24,minutes//5)))
            self.timeout_requested=False
            self.applied=False
            self.name.setText(report.get('name','Voice test'))
            source=json.loads((out/'source-manifest.json').read_text()).get('source_path','')
            self.recording=Path(source) if source and Path(source).is_file() else None
            self.recording_label.setText(Path(source).name if source else 'Saved recording')
            self.timer.stop()
            self.set_busy(False)
            self.show_result()
            self.refresh_saved_results()
            return True
        except (OSError,ValueError,KeyError) as error:
            self.status.setText(str(error))
            return False

    def choose_recording(self):
        value, _ = QFileDialog.getOpenFileName(self, 'Choose your local singing recording', str(Path.home() / 'Music'),
            'Audio (*.wav *.flac *.mp3 *.m4a *.ogg *.aif *.aiff);;All files (*)', options=QFileDialog.Option.DontUseNativeDialog)
        if value:
            self.recording = Path(value).resolve()
            self.recording_label.setText(self.recording.name)
            self.recording_label.setToolTip(str(self.recording))

    def choose_sample(self):
        value, _ = QFileDialog.getOpenFileName(self, 'Choose a separate singing test input', str(Path.home() / 'Music'),
            'Audio (*.wav *.flac *.mp3 *.m4a *.ogg);;All files (*)', options=QFileDialog.Option.DontUseNativeDialog)
        if value:
            self.sample = Path(value).resolve()
            self.sample_label.setText(self.sample.name)

    def start_training(self):
        if self.active():
            return
        if not self.recording or not self.recording.is_file():
            self.status.setText('Choose your singing recording first.')
            return
        if not self.name.text().strip():
            self.status.setText('Give the voice a name.')
            return
        if self.make_test.isChecked() and not self.sample.is_file():
            self.status.setText('Choose a separate test sample, or uncheck the listening comparison.')
            return
        offline_check()
        self.stop_playback()
        slug = re.sub(r'[^\w.-]+', '-', self.name.text().strip()).strip('.-')[:40] or 'my-voice'
        parent = APP / 'data/voices'
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        parent.chmod(0o700)
        self.output = parent / (time.strftime('%Y%m%d-%H%M%S-') + slug + '-' + uuid.uuid4().hex[:6])
        self.final_report = None
        self.applied = self.timeout_requested = False
        self.buffer = b''
        self.started = time.monotonic()
        args = [str(APP / 'training/run_test.py'), '--isolated', '--audio', str(self.recording),
                '--output', str(self.output), '--name', self.name.text().strip(),'--minutes',str(self.duration.value()*5)]
        if self.make_test.isChecked():
            args += ['--test-input', str(self.sample)]
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read_updates)
        # Do not call this handler "finished": QDialog already owns that Qt signal.
        self.process.finished.connect(self.on_training_process_finished)
        self.process.errorOccurred.connect(self.process_error)
        self.set_busy(True)
        self.status.setText('Checking local training models…')
        self.progress.setRange(0, 0)
        self.use_checkpoint.setVisible(False)
        for button in [self.play_before, self.play_after, self.stop_audio]:
            button.setEnabled(False)
        self.process.start(worker_python(), (["-X","utf8"] if IS_WINDOWS else [])+args)
        self.timer.start(500)
        self.tick()

    def set_busy(self, busy):
        for widget in [self.name, self.choose_recording_button, self.make_test, self.start_button,self.saved_jobs,self.duration]:
            widget.setEnabled(not busy)
        self.choose_sample_button.setEnabled(not busy and self.make_test.isChecked())
        self.cancel_button.setEnabled(busy)

    def read_updates(self):
        if not self.process:
            return
        self.buffer += bytes(self.process.readAllStandardOutput())
        while b'\n' in self.buffer:
            line, self.buffer = self.buffer.split(b'\n', 1)
            try:
                event = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if event.get('event') == 'finished':
                self.final_report = event['report']
            elif event.get('event') == 'progress':
                phase = event['phase']
                if event.get('total_batches') and 'Training' in phase:
                    batches = event.get('batches', 0)
                    completed = event.get('epochs_completed', 0)
                    phase += f" Pass {min(5, completed + 1)} of 5 · {batches} updates"
                    self.progress.setRange(0, event['total_batches'])
                    self.progress.setValue(batches)
                else:
                    self.progress.setRange(0, 0)
                self.status.setText(phase)

    def tick(self):
        if self.process is None:
            self.timer.stop()
            return
        if not self.active():
            # Reconcile an exited child even if a completion signal was missed.
            self.on_training_process_finished()
            return
        elapsed = time.monotonic() - self.started
        self.elapsed.setText(f'{clock(elapsed)} / {clock(self.limit_seconds)}')
        if self.active() and elapsed >= self.limit_seconds and not self.timeout_requested:
            self.cancel_training(timeout=True)

    def cancel_training(self, timeout=False):
        if not self.active():
            return
        self.timeout_requested = self.timeout_requested or timeout
        self.status.setText('Time limit reached. Stopping training…' if timeout else 'Stopping training…')
        self.cancel_button.setEnabled(False)
        process = self.process
        process.terminate()
        def force_stop():
            if self.process is process and self.active():
                process.kill()
        QTimer.singleShot(3000, force_stop)

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.final_report = {'status': 'failed', 'message': 'The local training controller could not start.'}
            self.on_training_process_finished()

    def on_training_process_finished(self, *_):
        if not self.process:
            return
        self.read_updates()
        self.process.deleteLater()
        self.process = None
        self.timer.stop()
        self.set_busy(False)
        if self.final_report is None and self.output:
            try:
                self.final_report = json.loads((self.output / 'ui-training-report.json').read_text())
            except (OSError, ValueError):
                pass
        self.show_result()
        self.refresh_saved_results()

    def show_result(self):
        report = self.final_report or {'status': 'failed', 'message': 'The training process stopped before completing.'}
        if self.timeout_requested:
            report.update(status='timed_out', message=f'The {self.limit_seconds//60}-minute limit was reached. Training has stopped.')
        self.final_report = report
        self.elapsed.setText(f"{clock(report.get('elapsed_seconds', time.monotonic() - self.started))} / {clock(report.get('limit_seconds',self.limit_seconds))}")
        self.details_button.setEnabled(bool(self.output and self.output.exists()))
        if report['status'] == 'complete' and report.get('checkpoint'):
            self.progress.setRange(0, 1)
            self.progress.setValue(1)
            self.apply_checkpoint(False)
        else:
            self.progress.setRange(0, 1)
            self.progress.setValue(0)
            self.status.setText(report.get('message', 'Training stopped. Your current voice selection is unchanged.'))
            self.use_checkpoint.setVisible(bool(report.get('checkpoint')))
        self.play_before.setEnabled(bool(self.output and (self.output / 'listen-source.wav').is_file()))
        self.play_after.setEnabled(bool(self.output and (self.output / 'listen-test-model.wav').is_file()))

    def apply_checkpoint(self, partial):
        if self.applied or not self.final_report or not self.output:
            return
        info = self.final_report.get('checkpoint', {})
        model, index = Path(info.get('model', '')), Path(info.get('index', ''))
        if (not model.is_file() or not index.is_file() or
                not model.resolve().is_relative_to(self.output.resolve()) or
                not index.resolve().is_relative_to(self.output.resolve())):
            self.status.setText('The saved model files could not be found.')
            return
        name = self.name.text().strip() + (' (partial test)' if partial else '')
        self.model_ready.emit(str(model), str(index), name)
        self.applied = True
        self.use_checkpoint.setVisible(False)
        self.status.setText(f"Test model ready: {info['training_batches']} update batches. “{name}” is selected in the app.")

    def play(self, filename):
        if self.parent() and self.output:
            self.parent().play(self.output / filename)
            self.stop_audio.setEnabled(True)

    def stop_playback(self):
        if self.parent():
            self.parent().stop_playback()
        self.stop_audio.setEnabled(False)

    def show_details(self):
        if not self.output:
            return
        text = []
        for name in ['ui-training-report.json', 'pipeline.log', 'preparing_dataset.log', 'training.log', 'testing_voice.log']:
            path = self.output / name
            if path.exists():
                text.append(name + '\n' + path.read_text(errors='replace')[-3500:])
        box = QMessageBox(self)
        box.setWindowTitle('Local training details')
        box.setText(f'Private results: {self.output}')
        box.setDetailedText('\n\n'.join(text))
        box.exec()

    def closeEvent(self, event):
        if self.active():
            answer = QMessageBox.question(self, 'Stop training?', 'Stop the running training job and close this window?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            process = self.process
            self.cancel_training()
            if not process.waitForFinished(4000):
                process.kill()
                process.waitForFinished(1000)
        self.stop_playback()
        event.accept()
