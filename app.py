from config import IS_WINDOWS, worker_python, script_arguments
"""Small native desktop interface for the existing offline ACE-Step CPU engine."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

from PySide6.QtCore import Qt, QProcess, QTimer, QLockFile
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox,
    QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QRadioButton, QScrollArea, QSlider, QSpinBox, QTabBar, QVBoxLayout, QWidget)

from worker import APP, BASE, offline_check, write_json
from config import tool
from music_controls import PRESETS,KEYS,next_seed
from render_recovery import generation_progress,saved_audio_for_attempt
from checkpoints import saved_steps,resumable
from cleanup_reuse import cached_cleanup_source

DEFAULT_STYLE = ("Heavy atmospheric alternative metal with shoegaze influences: dense layered distorted "
    "guitars playing the original riff, deep controlled bass, punchy organic rock drums, dark spacious "
    "ambience, wide guitars, centered kick and bass, warm detailed production and powerful dynamics.")
CSS = """
QWidget { background: #111722; color: #eef3fa; font-family: 'Noto Sans'; font-size: 13px; }
QFrame#card { background: #1b2433; border: 1px solid #303d50; border-radius: 12px; }
QFrame#card QLabel, QFrame#card QRadioButton { background: transparent; }
QLabel#title { font-size: 27px; font-weight: 650; }
QLabel#muted { color: #afbdd1; }
QLabel#section { font-size: 14px; font-weight: 650; }
QLabel#offline { color: #b4f2d3; background: #1b382f; padding: 7px 12px; border-radius: 12px; }
QLabel#percent { color: #b4f2d3; font-size: 20px; font-weight: 650; }
QPushButton { background: #29364a; border: 1px solid #40516b; border-radius: 8px; padding: 9px 13px; }
QPushButton:hover { background: #34455e; }
QPushButton:disabled { color: #76849a; background: #202a3a; border-color: #2d3a4e; }
QPushButton#primary { background: #b4f2d3; color: #12271e; font-weight: 700; padding: 12px 20px; border: none; }
QPushButton#primary:hover { background: #d0ffe6; }
QPushButton#primary:disabled { background: #365a4b; color: #95ada3; }
QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: #121b29; border: 1px solid #40516b; border-radius: 7px; padding: 7px; selection-background-color: #397860; }
QPlainTextEdit:focus { border-color: #a6e7c8; }
QComboBox::drop-down { border: none; width: 24px; }
QSlider::groove:horizontal { height: 6px; background: #43516a; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #b4f2d3; border-radius: 3px; }
QSlider::handle:horizontal { background: #d2ffe7; width: 18px; margin: -6px 0; border-radius: 9px; }
QProgressBar { border: none; background: #29364a; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: #b4f2d3; border-radius: 3px; }
QTabBar::tab { background: #1b2433; border: 1px solid #40516b; padding: 9px 16px; }
QTabBar::tab:selected { background: #365a4b; color: #d0ffe6; font-weight: 700; border-color: #b4f2d3; }
QRadioButton { spacing: 7px; }
QRadioButton::indicator { width: 15px; height: 15px; border-radius: 8px; border: 1px solid #8d9eb8; background: #111722; }
QRadioButton::indicator:checked { background: #b4f2d3; border: 2px solid #4e8d70; }
"""
CSS += f"""
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{(APP/'up.svg').as_posix()}"); width: 9px; height: 6px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QComboBox::down-arrow {{ image: url("{(APP/'down.svg').as_posix()}"); width: 9px; height: 6px; }}
QScrollArea {{ border: none; }}
"""


def label(text, kind=None):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if kind:
        widget.setObjectName(kind)
    return widget


def clock(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def probe(path):
    result = subprocess.run([tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file,pipe",
        "-show_entries", "format=duration", "-of", "json", str(path)], capture_output=True, text=True, timeout=15)
    if result.returncode:
        raise ValueError("This file could not be opened as local audio. Choose a WAV, MP3, FLAC or similar audio file.")
    duration = float(json.loads(result.stdout)["format"]["duration"])
    if not 0 < duration < 86400:
        raise ValueError("Choose an audio file shorter than 24 hours.")
    return duration


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Local Music Studio · Offline Music & Voice")
        self.setWindowIcon(QIcon(str(APP / "icon.svg")))
        available = QApplication.primaryScreen().availableGeometry()
        self.resize(820, min(940, available.height() - 60))
        self.setMinimumWidth(680)
        self.source = self.result = self.reference = self.job = None
        self.source_duration = 0
        self.voice_model = self.voice_index = None
        self.voice_name = ''
        self.training_dialog = None
        self.last_render = ''
        self.previous_audio=None
        self.restoring = True
        self.active_tab = 0
        self.tab_drafts = {}
        self.last_vocal_mode = 'my_voice'
        self.music_seed=20261114
        self.music_take=1
        self.applying_preset=False
        self.process = None
        self.stdout_buffer = b""
        self.playback = QProcess(self)
        self.playback.finished.connect(self.playback_finished)
        self.playback_stopped = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_clock)
        self.started = 0
        self.settings_path = APP / "state/settings.json"
        central = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(central)
        outer=QWidget()
        shell=QVBoxLayout(outer)
        shell.setContentsMargins(0,0,0,0)
        shell.setSpacing(0)
        shell.addWidget(scroll,1)
        self.setCentralWidget(outer)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 12, 20, 12)
        root.setSpacing(9)
        header = QHBoxLayout()
        heading = QVBoxLayout()
        heading.addWidget(label("Local Music Studio", "title"))
        heading.addWidget(label("Choose a task, add your audio, and hear a short test.", "muted"))
        header.addLayout(heading, 1)
        header.addWidget(label("●  Offline protection active", "offline"),0,Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(header)
        self.tabs = QTabBar()
        self.tabs.addTab('Vocals')
        self.tabs.addTab('Music / Cover')
        self.tabs.setExpanding(True)
        self.tabs.setAccessibleName('Vocals or music production')
        root.addWidget(self.tabs)

        task_box, task_layout = self.card()
        self.task_card = task_box
        task_layout.addWidget(label('What would you like to do?', 'section'))
        self.new_lyrics = QRadioButton('Sing new lyrics to a melody reference · experimental')
        self.change_voice = QRadioButton('Change the voice · keep the existing words and melody')
        self.tasks = QButtonGroup(self)
        self.tasks.addButton(self.new_lyrics)
        self.tasks.addButton(self.change_voice)
        task_layout.addWidget(self.new_lyrics)
        task_layout.addWidget(self.change_voice)
        self.new_lyrics.setChecked(True)
        self.new_lyrics.toggled.connect(self.task_changed)
        root.addWidget(task_box)

        file_box, file_layout = self.card()
        row = QHBoxLayout()
        text = QVBoxLayout()
        self.input_heading = label("1   Choose your melody reference", "section")
        text.addWidget(self.input_heading)
        self.file_label = label("No demo selected", "muted")
        self.file_label.setWordWrap(True)
        text.addWidget(self.file_label)
        row.addLayout(text, 1)
        self.choose = QPushButton("Choose audio…")
        self.choose.clicked.connect(self.choose_file)
        row.addWidget(self.choose)
        file_layout.addLayout(row)
        root.addWidget(file_box)

        style_box, style_layout = self.card()
        self.style_card=style_box
        style_layout.addWidget(label("Production style (optional)", "section"))
        self.style = QPlainTextEdit(DEFAULT_STYLE)
        self.style.setPlaceholderText("Describe guitars, drums, atmosphere and overall production…")
        self.style.setFixedHeight(94)
        self.style.setAccessibleName("Production style")
        style_layout.addWidget(self.style)
        row = QHBoxLayout()
        row.addWidget(label("Melody reference guidance · experimental", "section"), 1)
        self.percent = label("75%", "percent")
        row.addWidget(self.percent)
        style_layout.addLayout(row)
        self.preserve = QSlider(Qt.Orientation.Horizontal)
        self.preserve.setRange(0, 8)
        self.preserve.setValue(6)
        self.preserve.setAccessibleName("Original riff preservation")
        self.preserve.valueChanged.connect(lambda value: self.percent.setText(f"{value * 12.5:g}%"))
        style_layout.addWidget(self.preserve)
        row = QHBoxLayout()
        row.addWidget(label("More reinvention", "muted"))
        row.addStretch()
        row.addWidget(label("Closer to the original", "muted"))
        style_layout.addLayout(row)
        help_text = label("Higher values give the model more source guidance. High guidance can also retain the old words or suppress new singing. It is not an exact melody lock.", "muted")
        help_text.setWordWrap(True)
        style_layout.addWidget(help_text)
        # Production and guidance controls live under More options.

        vocal_card, vocal_layout = self.card()
        self.vocal_card = vocal_card
        self.lyrics_heading = label('2   Type the words you want sung', 'section')
        vocal_layout.addWidget(self.lyrics_heading)
        # Internal engine modes remain compatible with saved jobs; the UI has two tasks.
        self.vocal_mode = QComboBox()
        for text, value in [('Instrumental','instrumental'), ('AI singer','guide'),
                            ('Selected singer','my_voice'), ('Change voice','convert')]:
            self.vocal_mode.addItem(text,value)
        self.vocal_mode.hide()
        self.lyrics = QPlainTextEdit()
        self.lyrics.setPlaceholderText('Type a short phrase here, for example:\nHold the light through the rain')
        self.lyrics.setAccessibleName('Words to sing')
        self.lyrics.setFixedHeight(85)
        vocal_layout.addWidget(self.lyrics)
        self.voice_heading = label('3   Choose the singing voice', 'section')
        vocal_layout.addWidget(self.voice_heading)
        row = QHBoxLayout()
        self.saved_voices = QComboBox()
        self.saved_voices.setAccessibleName('Singing voice')
        self.saved_voices.activated.connect(self.choose_saved_voice)
        row.addWidget(self.saved_voices,1)
        self.train_voice_button=QPushButton('Train a new voice…')
        self.train_voice_button.clicked.connect(self.open_training_dialog)
        row.addWidget(self.train_voice_button)
        self.voice_choice_row = row
        vocal_layout.addLayout(row)
        self.voice_box = QWidget()
        voice_layout = QVBoxLayout(self.voice_box)
        voice_layout.setContentsMargins(0,0,0,0)
        self.voice_label = label('No voice model selected', 'muted')
        self.voice_label.setWordWrap(True)
        voice_layout.addWidget(self.voice_label)
        self.listen_voice = QPushButton('▶ Hear this voice’s saved test')
        self.listen_voice.clicked.connect(self.play_voice_test)
        self.listen_voice.setText('▶ Voice test')
        self.voice_choice_row.insertWidget(1,self.listen_voice)
        vocal_layout.addWidget(self.voice_box)
        self.dry_vocal = QCheckBox('My input is isolated singing, without instruments')
        vocal_layout.addWidget(self.dry_vocal)
        self.smooth_pitch = QCheckBox('Smooth pitch slips · keep natural vibrato')
        self.smooth_pitch.setToolTip('Gently repairs brief, large pitch-tracking jumps. No automatic tuning. May affect very fast ornaments; compare a short test.')
        quality_row=QHBoxLayout()
        quality_row.addWidget(self.smooth_pitch)
        self.reduce_artifacts = QCheckBox('Reduce voice artifacts · preserve vibrato')
        self.reduce_artifacts.setToolTip('The tested C settings: targeted octave repair, gentler voice blending and breath protection. Includes Smooth pitch slips. May slightly reduce voice similarity; compare a short test.')
        quality_row.addWidget(self.reduce_artifacts)
        quality_row.addStretch()
        vocal_layout.addLayout(quality_row)
        self.vocal_help = label('', 'muted')
        self.vocal_help.setWordWrap(True)
        vocal_layout.addWidget(self.vocal_help)
        self.vocal_mode.currentIndexChanged.connect(self.vocal_mode_changed)
        root.addWidget(vocal_card)

        self.music_card, music_layout = self.card()
        music_layout.addWidget(label('2   Shape the whole track', 'section'))
        self.music_intent = QComboBox()
        self.music_intent.addItem('Polish the original · keep notes and timing','polish')
        self.music_intent.addItem('AI cover · new music, saves progress','elevate')
        self.music_intent.addItem('AI reimagine · new arrangement, saves progress','reimagine')
        music_layout.addWidget(self.music_intent)
        self.polish_help=label('Gentle EQ, light compression and peak protection. Keeps the existing notes, timing and vocals. '
            'No AI regeneration, style change or automatic tuning. Input and Result are loudness-matched for a fair comparison.','muted')
        self.polish_help.setWordWrap(True)
        music_layout.addWidget(self.polish_help)
        self.cover_options=QWidget()
        cover_layout=QVBoxLayout(self.cover_options)
        cover_layout.setContentsMargins(0,0,0,0)
        music_layout.addWidget(self.cover_options)
        row=QHBoxLayout()
        row.addWidget(label('Production preset'))
        self.music_preset=QComboBox()
        self.music_preset.addItems(list(PRESETS))
        self.music_preset.setAccessibleName('Production preset')
        row.addWidget(self.music_preset,1)
        cover_layout.addLayout(row)
        row=QHBoxLayout()
        row.addWidget(label('Tempo'))
        self.music_bpm=QSpinBox()
        self.music_bpm.setRange(0,300);self.music_bpm.setSpecialValueText('Auto')
        self.music_bpm.setSuffix(' BPM');self.music_bpm.setAccessibleName('Music tempo')
        self.music_bpm.setToolTip('Auto leaves tempo unspecified; a number requests that tempo. This guides generation, not exact time stretching.')
        row.addWidget(self.music_bpm)
        row.addWidget(label('Key'))
        self.music_key=QComboBox()
        for key in KEYS:self.music_key.addItem(key or 'Auto',key)
        self.music_key.setAccessibleName('Music key')
        self.music_key.setToolTip('Requests a musical key; this is generation guidance, not guaranteed transposition.')
        row.addWidget(self.music_key,1)
        cover_layout.addLayout(row)
        self.music_style = QPlainTextEdit(DEFAULT_STYLE)
        self.music_style.setFixedHeight(80)
        self.music_style.setAccessibleName('Music production style')
        self.music_style.setPlaceholderText('Describe the genre, instruments, atmosphere and production you want…')
        cover_layout.addWidget(self.music_style)
        row=QHBoxLayout()
        row.addWidget(label('How closely should it follow the original?', 'section'),1)
        self.music_percent = label('75%', 'percent');row.addWidget(self.music_percent)
        cover_layout.addLayout(row)
        self.music_preserve = QSlider(Qt.Orientation.Horizontal)
        self.music_preserve.setRange(0,8);self.music_preserve.setValue(6)
        self.music_preserve.valueChanged.connect(lambda v:self.music_percent.setText(f'{v*12.5:g}%'))
        cover_layout.addWidget(self.music_preserve)
        row=QHBoxLayout();row.addWidget(label('Reimagine','muted'));row.addStretch();row.addWidget(label('Stay close','muted'))
        cover_layout.addLayout(row)
        note=label('Generates new music; notes may change. Long CPU runs can take hours. Audio is saved at the end; '
                   'AI covers save completed steps for resuming. Use a short test first.','muted')
        note.setWordWrap(True);cover_layout.addWidget(note)
        root.addWidget(self.music_card)
        self.music_card.hide()

        self.more_options = QCheckBox('More options · production, timing and model files')
        root.addWidget(self.more_options)
        self.advanced = QWidget()
        advanced_layout = QVBoxLayout(self.advanced)
        advanced_layout.setContentsMargins(0,0,0,0)
        advanced_layout.addWidget(style_box)
        model_box, model_layout = self.card()
        self.model_card=model_box
        model_layout.addWidget(label('Import a voice model (optional)', 'section'))
        row = QHBoxLayout()
        self.pick_voice = QPushButton('Choose .pth model…')
        self.pick_index = QPushButton('Choose .index (optional)…')
        self.clear_index = QPushButton('Clear index')
        self.pick_voice.clicked.connect(lambda:self.choose_voice_file(False))
        self.pick_index.clicked.connect(lambda:self.choose_voice_file(True))
        self.clear_index.clicked.connect(self.reset_index)
        for widget in [self.pick_voice,self.pick_index,self.clear_index]:row.addWidget(widget)
        model_layout.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(label('Pitch shift (0 keeps the original notes)'))
        self.voice_pitch = QSpinBox()
        self.voice_pitch.setRange(-12,12)
        self.voice_pitch.setSuffix(' semitones')
        row.addWidget(self.voice_pitch)
        model_layout.addLayout(row)
        advanced_layout.addWidget(model_box)
        options_box, options_layout = self.card()
        self.timing_card = options_box
        row = QHBoxLayout()
        self.preview = QRadioButton("Short test first")
        self.full = QRadioButton("Entire track")
        self.modes = QButtonGroup(self)
        self.modes.addButton(self.preview)
        self.modes.addButton(self.full)
        self.preview.setChecked(True)
        self.preview.toggled.connect(self.mode_changed)
        row.addWidget(label("Short test starts at"))
        self.start = QDoubleSpinBox()
        self.start.setRange(0, 86399)
        self.start.setDecimals(1)
        self.start.setSuffix(" sec")
        self.start.setFixedWidth(105)
        row.addWidget(self.start)
        options_layout.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(label("Time limit · 0 = none"))
        self.limit = QSpinBox()
        self.limit.setRange(0, 10080)
        self.limit.setSpecialValueText("No limit")
        self.limit.setValue(10)
        self.limit.setSuffix(" min")
        self.limit.setFixedWidth(130)
        row.addWidget(self.limit)
        row.addStretch()
        row.addWidget(label("CPU processing can take longer than playback", "muted"))
        options_layout.addLayout(row)
        note = label("AI: saves preparation and every completed step. Playable step audio adds time and disk space. A step in progress may need repeating after stopping.", "muted")
        note.setWordWrap(True)
        options_layout.addWidget(note)
        advanced_layout.addWidget(options_box)
        root.addWidget(self.advanced)
        self.advanced.hide()
        self.more_options.toggled.connect(self.advanced.setVisible)

        root.addStretch()
        bottom=QWidget()
        shell.addWidget(bottom)
        root=QVBoxLayout(bottom)
        root.setContentsMargins(25,8,25,18)
        root.setSpacing(10)

        length_row = QHBoxLayout()
        length_row.addWidget(label('Process:'))
        length_row.addWidget(self.preview)
        length_row.addWidget(self.full)
        length_row.addStretch()
        root.addLayout(length_row)
        row = QHBoxLayout()
        self.generate = QPushButton("Sing a short test")
        self.generate.setObjectName("primary")
        self.generate.clicked.connect(self.begin)
        self.resume_job=None
        self.resume_button=QPushButton("Resume saved run")
        self.resume_button.setEnabled(False)
        self.resume_button.clicked.connect(self.resume_render)
        row.addWidget(self.resume_button)
        self.cancel = QPushButton("Stop · keep progress")
        self.cancel.setEnabled(False)
        self.cancel.clicked.connect(self.cancel_job)
        row.addWidget(self.generate, 1)
        self.another_take=QPushButton('Create another take')
        self.another_take.setToolTip('Use the current music settings and a new random seed. Earlier completed takes remain in saved results.')
        self.another_take.clicked.connect(lambda:self.begin(new_take=True))
        row.addWidget(self.another_take)
        row.addWidget(self.cancel)
        root.addLayout(row)
        row = QHBoxLayout()
        self.status = label("Choose a demo to begin.", "muted")
        self.status.setWordWrap(True)
        self.elapsed = label("", "muted")
        row.addWidget(self.status, 1)
        row.addWidget(self.elapsed)
        root.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        root.addWidget(self.progress)

        player_box = QWidget()
        player_layout = QVBoxLayout(player_box)
        player_layout.setContentsMargins(0,0,0,0)
        player_layout.setSpacing(5)
        self.result_label = label("Listen and compare", "section")
        player_layout.addWidget(self.result_label)
        self.result_label.hide()
        row = QHBoxLayout()
        self.play_original = QPushButton("▶ Input")
        self.play_result = QPushButton("▶ Result")
        self.stop_audio = QPushButton("Stop audio")
        self.save = QPushButton("Save WAV as…")
        self.play_original.clicked.connect(self.play_original_section)
        self.play_result.clicked.connect(lambda: self.play(self.result))
        self.stop_audio.clicked.connect(self.stop_playback)
        self.save.clicked.connect(self.save_result)
        for button in [self.play_original, self.play_result, self.stop_audio, self.save]:
            row.addWidget(button)
            button.setEnabled(False)
        player_layout.addLayout(row)
        self.step_choice=QComboBox()
        self.step_choice.setAccessibleName("Saved AI steps")
        self.step_choice.addItem("Completed AI steps appear here",None)
        self.step_choice.activated.connect(self.choose_saved_step)
        root.addWidget(self.step_choice)
        self.history = QComboBox()
        self.history.setAccessibleName("Saved audio and stopped attempts")
        self.history.activated.connect(self.load_history)
        root.addWidget(self.history)
        self.result_words = label('', 'muted')
        self.result_words.setWordWrap(True)
        self.result_words.setMaximumHeight(55)
        player_layout.addWidget(self.result_words)
        root.addWidget(player_box)

        self.cleanup_panel=QWidget()
        cleanup_layout=QVBoxLayout(self.cleanup_panel)
        cleanup_layout.setContentsMargins(0,0,0,0)
        cleanup_layout.setSpacing(5)
        cleanup_layout.addWidget(label('Optional · clean up this result after listening', 'section'))
        cleanup_row=QHBoxLayout()
        self.cleanup_strength=QComboBox()
        self.cleanup_strength.addItem('Gentle','gentle');self.cleanup_strength.addItem('Strong','strong')
        self.cleanup_strength.setAccessibleName('Cleanup strength')
        self.cleanup_strength.setToolTip('Gentle fades gaps and brief glitches. Strong adds click repair and spectral noise/burst reduction; it may soften vocal texture. Neither changes the timing.')
        self.cleanup_button=QPushButton('Apply cleanup · new copy')
        self.cleanup_button.clicked.connect(self.begin_cleanup)
        cleanup_row.addWidget(self.cleanup_strength)
        cleanup_row.addWidget(self.cleanup_button)
        cleanup_layout.addLayout(cleanup_row)
        root.addWidget(self.cleanup_panel)
        self.cleanup_panel.hide()

        self.edit_controls = [self.music_preset,self.music_bpm,self.music_key,self.another_take,self.tabs, self.music_intent, self.music_style, self.music_preserve, self.choose, self.style, self.preserve, self.preview, self.full,
                              self.start, self.limit, self.history, self.vocal_mode, self.lyrics, self.voice_box,
                              self.train_voice_button, self.saved_voices, self.listen_voice, self.new_lyrics, self.change_voice,
                              self.dry_vocal, self.smooth_pitch, self.reduce_artifacts, self.cleanup_strength, self.cleanup_button, self.pick_voice, self.pick_index, self.clear_index, self.voice_pitch]
        self.restore_settings()
        self.refresh_saved_voices()
        self.task_changed()
        self.refresh_history()
        # Never replace the user's draft lyrics with an old render at startup.
        self.vocal_mode_changed()
        self.restoring = False
        self.lyrics.textChanged.connect(self.draft_changed)
        self.dry_vocal.toggled.connect(self.draft_changed)
        self.smooth_pitch.toggled.connect(self.draft_changed)
        self.reduce_artifacts.toggled.connect(self.artifact_option_changed)
        self.cleanup_strength.currentIndexChanged.connect(self.draft_changed)
        self.voice_pitch.valueChanged.connect(self.draft_changed)
        self.tabs.currentChanged.connect(self.switch_tab)
        self.music_intent.currentIndexChanged.connect(self.music_intent_changed)
        self.music_style.textChanged.connect(self.music_style_edited)
        self.music_preset.currentTextChanged.connect(self.apply_music_preset)
        self.music_bpm.valueChanged.connect(self.draft_changed)
        self.music_key.currentIndexChanged.connect(self.draft_changed)
        self.music_preserve.valueChanged.connect(self.draft_changed)

    def card(self):
        box = QFrame()
        box.setObjectName("card")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(17, 13, 17, 13)
        layout.setSpacing(9)
        return box, layout

    def mode_changed(self, preview):
        if hasattr(self, "start"):
            self.start.setEnabled(preview and not self.active())
            if self.limit.value() in (10,40):self.limit.setValue(10 if preview else 40)
            self.vocal_mode_changed()

    def active(self):
        return self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning

    def open_training_dialog(self, completed_job=None):
        if self.active():
            self.show_error('Finish or cancel the current render before training a voice.')
            return
        if self.training_dialog is not None:
            self.training_dialog.raise_()
            return
        self.stop_playback()
        from training_dialog import TrainingDialog
        try:
            dialog=TrainingDialog(self)
        except RuntimeError as error:
            self.show_error(str(error))
            return
        self.training_dialog=dialog
        dialog.model_ready.connect(self.install_trained_voice)
        if completed_job:
            dialog.restore_completed_result(completed_job)
        try:
            dialog.exec()
        finally:
            self.training_dialog=None
            dialog.deleteLater()

    def install_trained_voice(self, model, index, name):
        self.stop_playback()
        self.voice_model=Path(model)
        self.voice_index=Path(index)
        self.voice_name=name
        if self.vocal_mode.currentData() in ('instrumental','guide'):
            self.vocal_mode.setCurrentIndex(self.vocal_mode.findData('my_voice'))
        self.refresh_saved_voices()
        self.vocal_mode_changed()
        # A previous result used a different model; it remains in Saved renders.
        self.result=None
        self.reference=self.source
        self.play_result.setEnabled(False)
        self.save.setEnabled(False)
        self.history.setCurrentIndex(0)
        self.result_label.setText('New voice selected · generate a preview to hear it')
        self.result_words.clear()
        self.status.setText(f'“{name}” is selected. Generate a new preview.' if self.source else
                           f'“{name}” is selected. Choose a demo and enter your lyrics to begin.')
        self.elapsed.clear()
        self.progress.setRange(0,1)
        self.progress.setValue(0)
        self.save_settings()

    def input_state(self):
        return {'source':str(self.source) if self.source else None,
                'mode':'preview' if self.preview.isChecked() else 'full',
                'start_seconds':self.start.value(),'limit_minutes':self.limit.value(),
                'result':str(self.result) if self.result else '',
                'reference':str(self.reference) if self.reference else ''}

    def switch_tab(self, index):
        if index==self.active_tab:return
        if self.active():
            self.tabs.blockSignals(True);self.tabs.setCurrentIndex(self.active_tab);self.tabs.blockSignals(False)
            return
        self.stop_playback()
        self.tab_drafts[str(self.active_tab)]=self.input_state()
        if self.active_tab==0:self.last_vocal_mode=self.vocal_mode.currentData()
        self.active_tab=index
        previous=self.restoring;self.restoring=True
        state=self.tab_drafts.get(str(index),{})
        source=Path(state['source']) if state.get('source') else None
        self.clear_current_result()
        if source and source.is_file():
            try:self.load_source(source)
            except (ValueError,OSError):self.source=self.reference=None
        else:
            self.source=self.reference=None;self.source_duration=0
            self.file_label.setText('No track selected');self.play_original.setEnabled(False)
            self.generate.setEnabled(False)
        (self.full if state.get('mode')=='full' else self.preview).setChecked(True)
        self.start.setValue(float(state.get('start_seconds',0)))
        self.limit.setValue(int(state.get('limit_minutes',10)))
        result=Path(state['result']) if state.get('result') else None
        if result and result.is_file() and result.is_relative_to(APP/'data/jobs'):
            self.result=result
            reference=Path(state['reference']) if state.get('reference') else None
            self.reference=reference if reference and reference.is_file() else self.source
            self.play_result.setEnabled(True);self.save.setEnabled(True)
            self.result_label.setText('Saved vocal result' if index==0 else 'Saved music cover')
            self.result_label.show()
        mode='instrumental' if index==1 else self.last_vocal_mode
        if mode not in ('guide','my_voice','convert','instrumental'):mode='my_voice'
        if index==0 and mode=='instrumental':mode='my_voice' if self.voice_model else 'guide'
        self.vocal_mode.setCurrentIndex(self.vocal_mode.findData(mode))
        self.vocal_mode_changed();self.refresh_history()
        self.restoring=previous
        if not self.restoring:self.save_settings()

    def music_intent_changed(self, *_):
        if self.music_intent.currentData()!='polish':self.music_preserve.setValue(6 if self.music_intent.currentData()=='elevate' else 3)
        self.vocal_mode_changed()
        self.draft_changed()

    def apply_music_preset(self, name):
        text=PRESETS.get(name)
        if text:
            self.applying_preset=True
            try:self.music_style.setPlainText(text)
            finally:self.applying_preset=False
        self.draft_changed()

    def music_style_edited(self):
        if not self.restoring and not self.applying_preset:
            self.music_preset.blockSignals(True);self.music_preset.setCurrentIndex(0);self.music_preset.blockSignals(False)
        self.draft_changed()

    def cleanup_candidate(self):
        if not self.result or self.tabs.currentIndex()!=0:return None
        try:
            request=json.loads((self.result.parent/'request.json').read_text())
            return cached_cleanup_source({**request,'final_voice_cleanup':True},self.result,APP)
        except (OSError,ValueError):return None

    def update_cleanup_controls(self):
        if not hasattr(self,'cleanup_panel'):return
        base=self.cleanup_candidate()
        self.cleanup_panel.setVisible(bool(base))
        self.cleanup_strength.setEnabled(bool(base) and not self.active())
        self.cleanup_button.setEnabled(bool(base) and not self.active())
        postprocess=False
        if self.result:
            try:postprocess=json.loads((self.result.parent/'report.json').read_text()).get('postprocess_only',False)
            except (OSError,ValueError):pass
        self.play_original.setText('▶ Before cleanup' if postprocess else '▶ Input')
        self.play_result.setText('▶ After cleanup' if postprocess else '▶ Result')

    def artifact_option_changed(self, *_):
        self.smooth_pitch.setEnabled(not self.reduce_artifacts.isChecked() and not self.active())
        self.draft_changed()

    def production_settings(self):
        music=self.tabs.currentIndex()==1
        voice=self.voice_settings()
        if voice['vocal_mode'] not in ('my_voice','convert'):voice.update(reduce_voice_artifacts=False,final_voice_cleanup=False)
        if music:voice.update(vocal_mode='instrumental',lyrics='',voice_name='',voice_model='',voice_index='',smooth_pitch_slips=False,reduce_voice_artifacts=False,final_voice_cleanup=False,
            seed=self.music_seed,take_number=self.music_take,bpm=self.music_bpm.value(),keyscale=self.music_key.currentData(),production_preset=self.music_preset.currentText())
        if music and self.music_intent.currentData()=='polish':
            voice.update(music_process='polish',bpm=0,keyscale='',production_preset='Gentle polish')
            return {'style':'Gentle polish of the original performance','preservation':1.0,**voice}
        if music:voice['music_process']='cover'
        return {'style':(self.music_style if music else self.style).toPlainText().strip(),
                'preservation':(self.music_preserve if music else self.preserve).value()/8,**voice}

    def task_changed(self, *_):
        if not hasattr(self, 'vocal_mode') or not hasattr(self, 'generate'):
            return
        mode = 'instrumental' if self.tabs.currentIndex()==1 else ('convert' if self.change_voice.isChecked() else ('my_voice' if self.voice_model else 'guide'))
        self.vocal_mode.setCurrentIndex(self.vocal_mode.findData(mode))
        self.vocal_mode_changed()
        self.draft_changed()

    def vocal_mode_changed(self, *_):
        mode=self.vocal_mode.currentData()
        music=self.tabs.currentIndex()==1
        polishing=music and self.music_intent.currentData()=='polish'
        self.cover_options.setVisible(not polishing)
        self.polish_help.setVisible(polishing)
        self.another_take.setVisible(music and not polishing)
        self.another_take.setEnabled(music and bool(self.source) and not self.active())
        self.task_card.setVisible(not music)
        self.vocal_card.setVisible(not music)
        self.music_card.setVisible(music)
        self.model_card.setVisible(not music)
        self.more_options.setText('More options · timing' if music else 'More options · timing and voice settings')
        self.update_cleanup_controls()
        if music:
            self.style_card.hide()
            self.input_heading.setText('1   Choose your full demo or music reference')
            if hasattr(self,'generate'):
                short=self.preview.isChecked();self.preview.setText('10-second test')
                self.generate.setText(('Polish original · 10-second test' if short else 'Polish original · entire track') if polishing else ('Produce music · 10-second test' if short else 'Produce music · entire track'))
                if not self.active():self.status.setText('Keeps your existing performance. Compare Input and Result at matched loudness.' if polishing else 'AI cover generates a new arrangement; notes may change.')
            return
        converting = mode == 'convert'
        for radio, checked in [(self.change_voice,converting),(self.new_lyrics,not converting)]:
            radio.blockSignals(True);radio.setChecked(checked);radio.blockSignals(False)
        self.lyrics.setVisible(not converting)
        self.lyrics_heading.setVisible(not converting)
        self.voice_box.hide()
        self.dry_vocal.setVisible(converting)
        self.smooth_pitch.setVisible(mode in ('my_voice','convert'))
        self.reduce_artifacts.setVisible(mode in ('my_voice','convert'))
        self.smooth_pitch.setEnabled(not self.reduce_artifacts.isChecked() and not self.active())
        self.style_card.setVisible(not converting)
        self.voice_heading.setText('2   Choose the new voice' if converting else '3   Choose the singing voice')
        self.input_heading.setText('1   Choose audio with singing' if converting else '1   Choose your melody reference')
        self.vocal_help.hide()
        self.vocal_help.setText(
            'Keeps the existing words, melody and timing; changes the singer’s voice. '
            'An instrumental or humming input will not gain words. No typed lyrics are used.' if converting else
            'Experimental: tries to sing your typed words using the reference. The tune or words may change. '
            'For an exact melody, record a guide singing your words and use “Change the voice”.')
        model = self.voice_name or (self.voice_model.stem if self.voice_model else 'AI singer · no trained model')
        self.voice_label.setText('Selected voice: '+model)
        self.voice_label.setToolTip(str(self.voice_model or 'Generic generated singing voice'))
        self.listen_voice.setVisible(bool(self.voice_test_path()))
        if hasattr(self,'generate'):
            short = self.preview.isChecked()
            self.preview.setText('10-second test' if converting else '20-second test')
            self.generate.setText(('Change voice · 10-second test' if short else 'Change voice · entire input')
                                  if converting else ('Sing my lyrics · 20-second test' if short else 'Sing my lyrics · entire input'))
            if not self.active():
                self.status.setText('Keeps existing words and melody. Inputs without words will not gain lyrics.' if converting else
                                    'Experimental: the reference tune and typed words may change. For exact melody and words, convert a sung guide.')

        self.update_cleanup_controls()

    def draft_changed(self, *_):
        if not self.restoring and not self.active():
            self.save_settings()

    def refresh_saved_voices(self):
        self.saved_voices.blockSignals(True)
        self.saved_voices.clear()
        self.saved_voices.addItem('AI singer · no trained model',None)
        choices = []
        for folder in sorted((APP/'data/voices').glob('*'), reverse=True):
            try:
                report=json.loads((folder/'ui-training-report.json').read_text())
                if report.get('status')!='complete':continue
                info=report['checkpoint']
                model=Path(info['model']);index=Path(info['index'])
                if not model.is_file():continue
                name=report.get('name') or folder.name
                choices.append((name,model,index if index.is_file() else None))
            except (OSError,ValueError,KeyError,TypeError):continue
        if self.voice_model and not any(model==self.voice_model for _,model,_ in choices):
            choices.insert(0,(self.voice_name or self.voice_model.stem,self.voice_model,self.voice_index))
        for name, model, index in choices:
            self.saved_voices.addItem(name,{'name':name,'model':str(model),'index':str(index) if index else ''})
            if model==self.voice_model:self.saved_voices.setCurrentIndex(self.saved_voices.count()-1)
        self.saved_voices.blockSignals(False)

    def choose_saved_voice(self, index):
        info=self.saved_voices.itemData(index)
        self.voice_model=Path(info['model']) if info else None
        self.voice_index=Path(info['index']) if info and info.get('index') else None
        self.voice_name=info['name'] if info else ''
        self.clear_current_result()
        self.task_changed()

    def voice_test_path(self):
        if self.voice_model:
            path=self.voice_model.parent.parent/'listen-test-model.wav'
            if path.is_file():return path
        return None

    def play_voice_test(self):
        self.play(self.voice_test_path())

    def clear_current_result(self):
        self.result=None
        self.reference=self.source
        self.play_result.setEnabled(False)
        self.save.setEnabled(False)
        self.result_label.setText('Listen and compare')
        self.result_label.hide()
        self.result_words.clear()
        self.history.setCurrentIndex(0)
        self.update_cleanup_controls()

    def choose_voice_file(self, index):
        path,_=QFileDialog.getOpenFileName(self,'Choose local voice index' if index else 'Choose local RVC v2 model',
            str(Path.home()),'RVC index (*.index)' if index else 'RVC v2 model (*.pth)',options=QFileDialog.Option.DontUseNativeDialog)
        if path:
            if index:self.voice_index=Path(path).resolve()
            else:
                self.voice_model=Path(path).resolve()
                self.voice_name=''
            self.refresh_saved_voices();self.clear_current_result();self.task_changed()

    def reset_index(self):
        self.voice_index=None;self.vocal_mode_changed();self.save_settings()

    def show_error(self, message, details=""):
        box = QMessageBox(self)
        box.setWindowTitle("Local Music Studio")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(message)
        if details:
            box.setDetailedText(details[-6000:])
        box.exec()

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a local demo", str(self.source.parent if self.source else Path.home() / "Music"),
            "Audio (*.wav *.mp3 *.flac *.ogg *.m4a *.aiff *.aif *.opus *.aac);;All files (*)",
            options=QFileDialog.Option.DontUseNativeDialog)
        if path:
            try:
                self.load_source(Path(path))
                self.save_settings()
            except Exception as error:
                self.show_error(str(error))

    def load_source(self, path):
        path = Path(path).resolve(strict=True)
        duration = probe(path)
        self.stop_playback()
        self.source = self.reference = path
        self.source_duration = duration
        self.result = None
        self.file_label.setText(f"{path.name}  ·  {clock(duration)}")
        self.file_label.setToolTip(str(path))
        self.start.setMaximum(max(0, duration - 1))
        self.start.setValue(0)
        self.play_original.setEnabled(True)
        self.play_result.setEnabled(False)
        self.save.setEnabled(False)
        self.generate.setEnabled(True)
        self.status.setText("Ready. A preview is a good place to start.")
        self.result_label.setText("Listen and compare")
        self.result_label.hide()
        self.result_words.clear()
        self.elapsed.clear()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.history.setCurrentIndex(0)
        self.vocal_mode_changed()

    def restore_settings(self):
        self.generate.setEnabled(False)
        try:
            settings = json.loads(self.settings_path.read_text())
            self.style.setPlainText(settings.get("style", DEFAULT_STYLE))
            self.preserve.setValue(int(settings.get("preservation_steps", 6)))
            source = settings.get("source")
            if source and Path(source).is_file():
                self.load_source(Path(source))
            if settings.get("mode") == "full":
                self.full.setChecked(True)
            self.start.setValue(float(settings.get("start_seconds", 0)))
            self.limit.setValue(int(settings.get("limit_minutes", 10)))
            self.restore_voice_settings(settings)
            if self.vocal_mode.currentData()=='instrumental':
                self.vocal_mode.setCurrentIndex(self.vocal_mode.findData('my_voice' if self.voice_model else 'guide'))
            if settings.get('ui_version')!=2:
                self.preview.setChecked(True)
                self.limit.setValue(10)
                self.preserve.setValue(3)
            self.last_render=settings.get('last_render','')
            self.tab_drafts=settings.get('tab_inputs',{})
            self.last_vocal_mode=settings.get('vocals_task',self.vocal_mode.currentData())
            self.music_style.setPlainText(settings.get('music_style',DEFAULT_STYLE))
            self.music_intent.setCurrentIndex(max(0,self.music_intent.findData(settings.get('music_intent','polish'))))
            self.music_preserve.setValue(int(settings.get('music_preservation_steps',6)))
            self.music_bpm.setValue(int(settings.get('music_bpm',0)))
            self.music_key.setCurrentIndex(max(0,self.music_key.findData(settings.get('music_key',''))))
            self.music_preset.setCurrentText(settings.get('music_preset','Custom'))
            self.music_seed=int(settings.get('music_seed',20261114))
            self.music_take=int(settings.get('music_take',1))
            self.active_tab=1 if settings.get('active_tab')==1 else 0
            self.tabs.setCurrentIndex(self.active_tab)
        except (OSError, ValueError, KeyError):
            pass

    def save_settings(self):
        self.tab_drafts[str(self.active_tab)]=self.input_state()
        if self.active_tab==0:self.last_vocal_mode=self.vocal_mode.currentData()
        write_json(self.settings_path, {"ui_version":2,"source": str(self.source) if self.source else None,
            "style": self.style.toPlainText(), "preservation_steps": self.preserve.value(),
            "mode": "preview" if self.preview.isChecked() else "full",
            "start_seconds": self.start.value(), "limit_minutes": self.limit.value(),
            "last_render":str(self.result.parent) if self.result else '',
            'active_tab':self.tabs.currentIndex(),'tab_inputs':self.tab_drafts,'vocals_task':self.last_vocal_mode,
            'music_style':self.music_style.toPlainText(),'music_intent':self.music_intent.currentData(),
            'music_preservation_steps':self.music_preserve.value(),'music_bpm':self.music_bpm.value(),
            'music_key':self.music_key.currentData(),'music_preset':self.music_preset.currentText(),
            'music_seed':self.music_seed,'music_take':self.music_take,**self.voice_settings()})

    def voice_settings(self):
        return {'vocal_mode':self.vocal_mode.currentData(),'lyrics':self.lyrics.toPlainText(),
            'voice_name':self.voice_name,
            'voice_model':str(self.voice_model) if self.voice_model else '',
            'voice_index':str(self.voice_index) if self.voice_index else '',
            'smooth_pitch_slips':self.smooth_pitch.isChecked(),
            'reduce_voice_artifacts':self.reduce_artifacts.isChecked(),
            'final_voice_cleanup':False,
            'cleanup_strength':self.cleanup_strength.currentData(),
            'voice_pitch':self.voice_pitch.value(),'dry_vocal':self.dry_vocal.isChecked()}

    def restore_voice_settings(self, settings):
        self.voice_model=Path(settings['voice_model']) if settings.get('voice_model') else None
        self.voice_index=Path(settings['voice_index']) if settings.get('voice_index') else None
        self.voice_name=settings.get('voice_name','')
        self.lyrics.setPlainText(settings.get('lyrics',''))
        self.voice_pitch.setValue(int(settings.get('voice_pitch',0)))
        self.dry_vocal.setChecked(bool(settings.get('dry_vocal',False)))
        self.smooth_pitch.setChecked(bool(settings.get('smooth_pitch_slips',False)))
        self.reduce_artifacts.setChecked(bool(settings.get('reduce_voice_artifacts',False)))
        self.cleanup_strength.setCurrentIndex(max(0,self.cleanup_strength.findData(settings.get('cleanup_strength','gentle'))))
        index=self.vocal_mode.findData(settings.get('vocal_mode','instrumental'))
        self.vocal_mode.setCurrentIndex(max(0,index));self.vocal_mode_changed()
        if not self.restoring:self.refresh_saved_voices()

    def begin_cleanup(self, *_):
        if self.active() or self.training_dialog is not None and self.training_dialog.active():return
        base=self.cleanup_candidate()
        if not base:
            self.show_error('Choose a completed voice conversion with its saved vocal files first.')
            return
        request=json.loads((base/'request.json').read_text())
        request.update(final_voice_cleanup=True,cleanup_strength=self.cleanup_strength.currentData(),
                       cleanup_from_job=str(base),limit_seconds=self.limit.value()*60 or None)
        self.stop_playback()
        self.save_settings()
        self.previous_audio={'result':self.result,'reference':self.reference}
        self.job=APP/'data/jobs'/(time.strftime('%Y%m%d-%H%M%S-cleanup-')+uuid.uuid4().hex[:8])
        self.job.mkdir(mode=0o700,parents=True)
        write_json(self.job/'request.json',request)
        self.start_worker()
        self.status.setText('Cleaning the saved conversion · no voice generation · saving a new copy…')

    def begin(self, *_, new_take=False):
        if self.active() or self.training_dialog is not None and self.training_dialog.active():
            return
        if not self.source or not self.source.is_file():
            self.show_error("Choose a local demo first.")
            return
        production=self.production_settings()
        if production['vocal_mode']!='convert' and (not production['style'] or len(production['style']) > 6000):
            self.show_error("Describe the production style in up to 6,000 characters.")
            return
        if self.full.isChecked() and self.source_duration > 600:
            self.show_error("Full demos are limited to 10 minutes in this app. Choose a preview section or a shorter recording.")
            return
        voice_mode=self.vocal_mode.currentData()
        if voice_mode in ('guide','my_voice') and not self.lyrics.toPlainText().strip():
            self.show_error('Enter the lyrics you want sung.');return
        if voice_mode in ('my_voice','convert') and (not self.voice_model or not self.voice_model.is_file()):
            self.show_error('Choose a trained voice from the voice list, or click Train a new voice. Changing a voice needs a trained model.');return
        if self.full.isChecked():
            ai_generation=production['vocal_mode']!='convert' and production.get('music_process')!='polish'
            warning=('Completed AI steps and their audio are saved automatically. Resume continues from the latest saved step. '
                     'Preparing and decoding full tracks can take a long time on this CPU. ' if ai_generation else '')
            answer=QMessageBox.question(self, 'Process the entire input?',
                f'This will process {clock(self.source_duration)} of audio. On this CPU it can take much longer than the audio itself. '
                f'Time limit: {str(self.limit.value())+" minutes" if self.limit.value() else "none"}. '+warning+'Continue?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer!=QMessageBox.StandardButton.Yes:return
        if new_take and self.tabs.currentIndex()==1 and self.music_intent.currentData()!='polish':
            self.music_seed=next_seed(self.music_seed)
            self.music_take+=1
            production.update(seed=self.music_seed,take_number=self.music_take)
        self.stop_playback()
        self.save_settings()
        self.job = APP / "data/jobs" / (time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8])
        self.job.mkdir(mode=0o700, parents=True)
        request = {"source": str(self.source), "style": self.style.toPlainText().strip(),
            "preservation": self.preserve.value() / 8, "start_seconds": self.start.value(),
            "mode": "preview" if self.preview.isChecked() else "full", "limit_seconds": self.limit.value() * 60 or None}
        request.update(production)
        if voice_mode=='convert':request['lyrics']=''
        write_json(self.job / "request.json", request)
        self.previous_audio={'result':self.result,'reference':self.reference} if self.result and self.result.is_file() else None
        if not self.previous_audio:
            self.result=None
            self.reference=self.source
        self.play_result.setEnabled(bool(self.previous_audio))
        self.save.setEnabled(bool(self.previous_audio))
        self.result_label.setText('Processing new audio · earlier result retained' if self.previous_audio else 'Processing your audio…')
        self.result_words.setText('Words requested (not a transcript): '+request['lyrics'] if voice_mode in ('guide','my_voice') else 'Original performance · gentle polish' if production.get('music_process')=='polish' else 'Instrumental music cover' if voice_mode=='instrumental' else 'Existing words and melody · voice conversion only')
        self.resume_job=self.job
        self.step_choice.clear();self.step_choice.addItem("Completed AI steps appear here",None)
        self.start_worker()

    def start_worker(self, resume=False):
        for widget in self.edit_controls:
            widget.setEnabled(False)
        self.resume_button.setEnabled(False)
        self.generate.setEnabled(False)
        self.cancel.setEnabled(True)
        self.progress.setRange(0, 0)
        self.started = time.monotonic()
        self.stdout_buffer = b""
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read_worker)
        self.process.finished.connect(self.worker_finished)
        self.process.errorOccurred.connect(self.worker_error)
        self.process.start(worker_python(), script_arguments(APP/"worker.py", "--job", self.job, *(["--resume"] if resume else [])))
        self.status.setText("Checking your demo…")
        self.timer.start(500)
        self.update_clock()

    def update_clock(self):
        self.elapsed.setText(f"{clock(time.monotonic() - self.started)} / {clock(self.limit.value() * 60) if self.limit.value() else 'No limit'}")

    def read_worker(self):
        if not self.process:
            return
        self.stdout_buffer += bytes(self.process.readAllStandardOutput())
        while b"\n" in self.stdout_buffer:
            line, self.stdout_buffer = self.stdout_buffer.split(b"\n", 1)
            try:
                update = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if "phase" in update:
                self.status.setText(update["phase"])
            if "saved_steps" in update:
                self.update_saved_steps(self.job,update['saved_steps'])

    def worker_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.worker_finished()

    def worker_finished(self, *_):
        if not self.process:
            return
        self.read_worker()
        self.process.deleteLater()
        self.process = None
        self.timer.stop()
        for widget in self.edit_controls:
            widget.setEnabled(True)
        self.start.setEnabled(self.preview.isChecked())
        self.vocal_mode_changed()
        self.generate.setEnabled(bool(self.source))
        self.cancel.setEnabled(False)
        self.resume_job=self.job if resumable(self.job) else None
        self.resume_button.setEnabled(bool(self.resume_job))
        self.update_saved_steps(self.job)
        self.progress.setRange(0, 1)
        try:
            report = json.loads((self.job / "report.json").read_text())
        except (OSError, ValueError):
            report = {"status": "failed", "message": "The local worker stopped unexpectedly."}
        self.elapsed.setText(clock(report.get("elapsed_seconds", time.monotonic() - self.started)))
        if report["status"] == "complete" and (self.job / "result.wav").is_file():
            self.resume_job=None;self.resume_button.setEnabled(False)
            self.result = self.job / "result.wav"
            self.reference = self.job / ('comparison-original.wav' if report.get('music_process')=='polish' else 'original.wav')
            if report.get('postprocess_only') and report.get('reused_conversion'):
                self.reference=self.job/'before-cleanup.wav'
                if not self.reference.is_file():self.reference=Path(report['reused_conversion'])/'result.wav'
            self.play_result.setEnabled(True)
            self.save.setEnabled(True)
            self.progress.setValue(1)
            self.status.setText('Cleanup ready · compare Before cleanup and After cleanup. The conversion is unchanged.' if report.get('postprocess_only') else 'Ready · listen to Result first. Cleanup is a separate optional step below.')
            title='AI guide singing' if report.get('vocal_mode')=='guide' else 'Selected voice model' if report.get('vocal_mode') in ('my_voice','convert') else 'Polished original' if report.get('music_process')=='polish' else 'Your production'
            self.result_label.show()
            self.result_label.setText(f"{title} · {clock(report['audio']['duration_seconds'])}" + (" · "+report.get("voice",{}).get("final_cleanup",{}).get("strength","gentle").title()+" cleanup" if report.get("voice",{}).get("final_cleanup",{}).get("enabled") else " · artifact reduction on" if report.get("voice",{}).get("artifact_reduction",{}).get("enabled") else " · pitch smoothing on" if report.get('voice',{}).get('pitch_smoothing',{}).get('enabled') else ""))
            self.refresh_history(self.job)
            self.previous_audio=None
        else:
            self.progress.setValue(0)
            message = report.get("message", "The render stopped before producing audio.")
            self.status.setText(message)
            progress=report.get('last_progress')
            if not progress and (self.job/'generation.log').exists():progress=generation_progress((self.job/'generation.log').read_text(errors='replace'))
            if progress:
                message+=' '+progress['phase']+('. Saved progress is ready to resume.' if resumable(self.job) else '. No preparation stage or AI step finished yet.')
                self.status.setText(message)
            self.result_label.setText('No completed audio from this attempt')
            try:request=json.loads((self.job/'request.json').read_text())
            except (OSError,ValueError):request={}
            steps=saved_steps(self.job)
            playable=next((item['audio'] for item in reversed(steps) if item['audio']),None)
            recovery=({'result':playable,'reference':self.job/'original.wav','source_name':'saved AI step'} if playable else self.previous_audio or saved_audio_for_attempt(APP/'data/jobs',request,report))
            if recovery and recovery.get('result') and Path(recovery['result']).is_file():
                self.result=Path(recovery['result']);self.reference=recovery.get('reference') or self.source
                self.play_result.setEnabled(True);self.save.setEnabled(True)
                self.result_label.setText(('Saved AI step · rough intermediate' if playable else 'Earlier saved result available · '+recovery.get('source_name',self.source.name if self.source else 'audio')))
                self.result_label.show();self.result_words.setText('Choose a saved step below to listen or Save as. Resume continues the same run.' if playable else 'The latest attempt stopped; this player contains earlier completed audio.')
            self.previous_audio=None
            self.refresh_history()
            if report["status"] not in ("cancelled","timed_out") or not resumable(self.job):
                details = ""
                for name in ["conversion.log", "generation.log", "voice.log"]:
                    path = self.job / name
                    if path.exists():
                        details += path.read_text(errors="replace")[-4000:]
                self.show_error(message, details)
        self.update_cleanup_controls()

    def update_saved_steps(self, job, steps=None, autoplay=True):
        steps=saved_steps(job) if steps is None else steps
        playable=[item for item in steps if item.get('audio')]
        old=self.step_choice.currentData()
        paths=[item['audio'] for item in playable]
        existing=[self.step_choice.itemData(i) for i in range(1,self.step_choice.count())]
        if existing==paths:return
        follow=(old is None or existing and old==existing[-1]) and self.playback.state()==QProcess.ProcessState.NotRunning
        self.step_choice.blockSignals(True);self.step_choice.clear()
        self.step_choice.addItem("Saved steps · rough audio, before voice conversion",None)
        for item in playable:
            self.step_choice.addItem(f"Step {item['step']}/8 · Listen / Save as",item['audio'])
        target=paths[-1] if paths and follow else old
        index=self.step_choice.findData(target)
        self.step_choice.setCurrentIndex(max(0,index));self.step_choice.blockSignals(False)
        if autoplay and index>0:self.choose_saved_step(index)

    def choose_saved_step(self,index):
        value=self.step_choice.itemData(index)
        if not value:return
        path=Path(value)
        if not path.is_file():return
        self.stop_playback()
        self.result=path;self.reference=path.parent.parent/'original.wav'
        self.play_result.setEnabled(True);self.save.setEnabled(True)
        self.result_label.show();self.result_label.setText(self.step_choice.itemText(index)+' · rough intermediate')
        self.result_words.setText('Saved audio from this completed AI step. Voice conversion is applied only to the finished take.')
        self.update_cleanup_controls()

    def resume_render(self):
        if self.active() or self.training_dialog is not None and self.training_dialog.active():return
        job=self.resume_job
        if not job or not resumable(job):
            self.show_error('Select a saved run with a checkpoint from History.');return
        try:
            request=json.loads((job/'request.json').read_text())
            request['limit_seconds']=self.limit.value()*60 or None
            write_json(job/'request.json',request)
        except (OSError,ValueError) as error:
            self.show_error(str(error));return
        self.job=job
        self.previous_audio={'result':self.result,'reference':self.reference} if self.result and self.result.is_file() else None
        self.start_worker(resume=True)

    def cancel_job(self):
        if self.active():
            self.cancel.setEnabled(False)
            self.status.setText("Stopping · keeping completed steps and audio…")
            self.process.terminate()

    def refresh_history(self, selected=None):
        self.history.blockSignals(True)
        self.history.clear()
        self.history.addItem("Saved audio / stopped attempts…", None)
        jobs = APP / "data/jobs"
        for job in sorted(jobs.glob("*"), reverse=True)[:100]:
            try:
                report = json.loads((job / "report.json").read_text())
                request = json.loads((job / "request.json").read_text())
                if report['status']!='complete' or not (job/'result.wav').is_file():
                    if report['status'] in ('failed','timed_out','cancelled','running'):
                        music=request.get('vocal_mode','instrumental')=='instrumental'
                        if music==(self.tabs.currentIndex()==1):
                            self.history.addItem(f"{'Resume available' if resumable(job) else 'Stopped'} · {Path(request['source']).name}",str(job))
                    continue
                music=request.get('vocal_mode','instrumental')=='instrumental'
                if music!=(self.tabs.currentIndex()==1):continue
                name = Path(request["source"]).name
                date = report["started_utc"][:16].replace("T", " ")
                self.history.addItem(f"{date} UTC · {name} · {clock(report['audio']['duration_seconds'])}" + (f" · take {request['take_number']}" if request.get('take_number') else "") + (" · polished original" if request.get('music_process')=='polish' else "") + (" · "+request.get("cleanup_strength","gentle").title()+" cleanup" if request.get("final_voice_cleanup") else " · fewer artifacts" if request.get('reduce_voice_artifacts') else " · smoothed" if request.get('smooth_pitch_slips') else ""), str(job))
                if selected == job:
                    self.history.setCurrentIndex(self.history.count() - 1)
            except (OSError, ValueError, KeyError):
                continue
        self.history.blockSignals(False)

    def load_history(self, index):
        value = self.history.itemData(index)
        if not value or self.active():
            return
        previous_restoring=self.restoring
        self.restoring=True
        try:
            job = Path(value)
            request = json.loads((job / "request.json").read_text())
            report = json.loads((job / "report.json").read_text())
            if report.get('status')!='complete':
                if resumable(job):
                    self.job=job;self.resume_job=job
                    self.resume_button.setEnabled(True)
                    self.update_saved_steps(job)
                    self.status.setText('Saved run: '+Path(request['source']).name+'. Set a time limit (0 = none), then Resume saved run.')
                    return
                progress=report.get('last_progress')
                if not progress and (job/'generation.log').exists():progress=generation_progress((job/'generation.log').read_text(errors='replace'))
                text=report.get('message','This attempt did not complete.')
                if progress:text+=' '+progress['phase']+'. No resumable AI checkpoint exists.'
                details=(job/'generation.log').read_text(errors='replace')[-6000:] if (job/'generation.log').exists() else ''
                self.show_error(text,details)
                return
            self.tabs.setCurrentIndex(1 if request.get('vocal_mode','instrumental')=='instrumental' else 0)
            source = Path(request["source"])
            source_exists = source.is_file()
            self.load_source(source if source_exists else job / "original.wav")
            if self.tabs.currentIndex()==0:
                self.style.setPlainText(request["style"])
                self.preserve.setValue(round(request["preservation"] * 8))
            if self.tabs.currentIndex()==1:
                self.music_intent.blockSignals(True)
                self.music_intent.setCurrentIndex(self.music_intent.findData('polish' if request.get('music_process')=='polish' else 'elevate'))
                self.music_intent.blockSignals(False)
                if request.get('music_process')!='polish':
                    self.music_style.setPlainText(request["style"])
                    self.music_preserve.setValue(round(request["preservation"]*8))
                    self.music_bpm.setValue(int(request.get('bpm',0)))
                    self.music_key.setCurrentIndex(max(0,self.music_key.findData(request.get('keyscale',''))))
                    self.music_preset.blockSignals(True)
                    self.music_preset.setCurrentText(request.get('production_preset','Custom'))
                    self.music_preset.blockSignals(False)
                    self.music_seed=int(request.get('seed',20261114))
                    self.music_take=int(request.get('take_number',1))
            (self.preview if request["mode"] == "preview" else self.full).setChecked(True)
            self.start.setValue(request.get("start_seconds", 0) if source_exists else 0)
            self.limit.setValue((request.get("limit_seconds") or 0) // 60)
            if self.tabs.currentIndex()==0:self.restore_voice_settings(request)
            else:self.vocal_mode.setCurrentIndex(self.vocal_mode.findData('instrumental'))
            self.result_words.setText('Words requested (not a transcript): '+request.get('lyrics','') if request.get('vocal_mode') in ('guide','my_voice') else 'Original performance · gentle polish' if request.get('music_process')=='polish' else 'Instrumental music cover' if request.get('vocal_mode','instrumental')=='instrumental' else 'Existing words and melody · voice conversion only')
            self.resume_job=None;self.resume_button.setEnabled(False)
            self.update_saved_steps(job,autoplay=False)
            self.result = job / "result.wav"
            self.reference = job / ('comparison-original.wav' if report.get('music_process')=='polish' else 'original.wav')
            if report.get('postprocess_only') and report.get('reused_conversion'):
                self.reference=job/'before-cleanup.wav'
                if not self.reference.is_file():self.reference=Path(report['reused_conversion'])/'result.wav'
            self.play_result.setEnabled(True)
            self.save.setEnabled(True)
            title='Saved selected-voice render' if request.get('vocal_mode') in ('my_voice','convert') else 'Saved AI guide singing' if request.get('vocal_mode')=='guide' else 'Polished original' if report.get('music_process')=='polish' else 'Saved production'
            self.result_label.show()
            self.result_label.setText(f"{title} · {clock(report['audio']['duration_seconds'])}" + (" · "+report.get("voice",{}).get("final_cleanup",{}).get("strength","gentle").title()+" cleanup" if report.get("voice",{}).get("final_cleanup",{}).get("enabled") else " · artifact reduction on" if report.get("voice",{}).get("artifact_reduction",{}).get("enabled") else " · pitch smoothing on" if report.get('voice',{}).get('pitch_smoothing',{}).get('enabled') else ""))
            self.vocal_mode_changed()
            self.status.setText('Cleanup loaded · compare Before cleanup and After cleanup.' if report.get('postprocess_only') else 'Polished original loaded. Input and Result are loudness-matched.' if report.get('music_process')=='polish' else 'Saved render loaded. Listen first; cleanup is an optional separate step below.')
            self.elapsed.setText(clock(report["elapsed_seconds"]))
            self.progress.setValue(1)
            self.refresh_history(job)
        except Exception as error:
            self.show_error(f"Could not open this saved render: {error}")
        finally:
            self.restoring=previous_restoring
        if not self.restoring:self.save_settings()

    def play_original_section(self):
        path = self.reference or self.source
        if path == self.source and self.preview.isChecked():
            self.play(path, self.start.value(), 20 if self.vocal_mode.currentData() in ('guide','my_voice') else 10)
        else:
            self.play(path)

    def play(self, path, start=None, duration=None):
        if not path or not Path(path).is_file():
            return
        self.stop_playback()
        self.playback_stopped = False
        command = ["-nodisp", "-autoexit", "-loglevel", "error", "-protocol_whitelist", "file,pipe"]
        if start is not None:
            command += ["-ss", str(start)]
        if duration is not None:
            command += ["-t", str(duration)]
        self.playback.start(tool("ffplay"), [*command, "-i", str(path)])
        self.stop_audio.setEnabled(True)

    def stop_playback(self):
        self.playback_stopped = True
        if self.playback.state() != QProcess.ProcessState.NotRunning:
            self.playback.terminate()
            if not self.playback.waitForFinished(1000):
                self.playback.kill()
                self.playback.waitForFinished(1000)
        if hasattr(self, "stop_audio"):
            self.stop_audio.setEnabled(False)

    def playback_finished(self, code, *_):
        self.stop_audio.setEnabled(False)
        if code and not self.playback_stopped:
            details = bytes(self.playback.readAllStandardError()).decode(errors="replace")
            self.show_error("Audio playback could not start. You can still save the WAV and open it in your usual player.", details)

    def save_result(self):
        if not self.result:
            return
        selected_audio=self.result
        spec={}
        try:spec=json.loads(((selected_audio.parent.parent if selected_audio.parent.name=='checkpoints' else selected_audio.parent)/'request.json').read_text())
        except (OSError,ValueError):pass
        suffix='polished' if spec.get('music_process')=='polish' else 'AI-cover' if spec.get('vocal_mode','instrumental')=='instrumental' else 'voice'
        if spec.get('reduce_voice_artifacts'):suffix='voice-cleaner'
        if spec.get('final_voice_cleanup'):suffix='voice-cleanup-'+spec.get('cleanup_strength','gentle')
        if selected_audio.parent.name=='checkpoints':suffix='AI-'+selected_audio.stem
        stem=Path(spec.get('source',str(self.source))).stem
        suggested=Path.home()/'Music'/f'{stem}-{suffix}.wav' 
        value, _ = QFileDialog.getSaveFileName(self, "Save generated WAV", str(suggested), "WAV audio (*.wav)",
            options=QFileDialog.Option.DontUseNativeDialog)
        if not value:
            return
        destination = Path(value).expanduser()
        if not destination.suffix:
            destination = destination.with_suffix(".wav")
        try:
            protected = [self.source, self.reference,Path(spec['source']) if spec.get('source') else None]
            if any(p and (destination.resolve() == Path(p).resolve() or
                   destination.exists() and os.path.samefile(destination, p)) for p in protected):
                raise ValueError("Choose a new filename. The original recording cannot be overwritten here.")
            if destination.suffix.lower() != '.wav':
                raise ValueError('Choose a .wav filename for the exported audio.')
            if destination.resolve() == selected_audio.resolve():
                self.status.setText(f"Already saved: {destination}")
                return
            if any(destination.resolve().is_relative_to(p) for p in [BASE / "models", BASE / "native", APP]):
                raise ValueError("Save outside the app's own folder, for example in Music.")
            with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".ace-step-", delete=False) as temporary:
                name = Path(temporary.name)
            try:
                shutil.copyfile(selected_audio, name)
                name.replace(destination)
            finally:
                name.unlink(missing_ok=True)
            self.status.setText(f"Saved: {destination}")
        except Exception as error:
            self.show_error(str(error))

    def closeEvent(self, event):
        if self.training_dialog is not None:
            dialog=self.training_dialog
            dialog.close()
            if dialog.active():
                event.ignore()
                return
        if self.active():
            answer = QMessageBox.question(self, "Stop current render?", "Stop the running render and close the app? Your original will be unchanged.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.cancel_job()
            if not self.process.waitForFinished(3500):
                self.process.kill()
                self.process.waitForFinished(1000)
        self.stop_playback()
        self.save_settings()
        event.accept()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", type=Path)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument('--training-result',type=Path)
    parser.add_argument('--train-voice',action='store_true')
    parser.add_argument('--music-tab',action='store_true')
    parser.add_argument('--polish-original',action='store_true')
    parser.add_argument('--open-result',type=Path)
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Local Music Studio")
    app.setDesktopFileName("local-music-studio")
    app.setStyle("Fusion")
    app.setStyleSheet(CSS)
    try:
        offline_check()
    except RuntimeError as error:
        QMessageBox.critical(None, "Offline protection required", str(error))
        return 1
    app_lock = QLockFile(str(APP / "state/app.lock"))
    app_lock.setStaleLockTime(0)
    if not app_lock.tryLock(0):
        QMessageBox.information(None, "Already open", "Local Music Studio is already open. Switch to its window to continue.")
        return 0
    window = Window()
    if args.demo:
        window.load_source(args.demo)
    window.show()
    if args.music_tab or args.polish_original:window.tabs.setCurrentIndex(1)
    if args.polish_original:window.music_intent.setCurrentIndex(window.music_intent.findData('polish'))
    if args.open_result:
        result_job=args.open_result.resolve()
        if result_job.is_relative_to((APP/'data/jobs').resolve()):
            request=json.loads((result_job/'request.json').read_text())
            window.tabs.setCurrentIndex(1 if request.get('vocal_mode','instrumental')=='instrumental' else 0)
            window.refresh_history()
            index=window.history.findData(str(result_job))
            if index>0:window.load_history(index)
    if args.train_voice:
        QTimer.singleShot(200,window.open_training_dialog)
    elif args.training_result:
        QTimer.singleShot(200,lambda:window.open_training_dialog(args.training_result))
    if args.snapshot:
        QTimer.singleShot(1500, lambda: (window.training_dialog or window).grab().save(str(args.snapshot)))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
