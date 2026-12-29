"""Workflow regression tests. No model inference or private files are used."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
import app as studio

class SimpleWorkflows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt=QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name).resolve()
        (self.root/'state').mkdir()
        self.app_patch=patch.object(studio,'APP',self.root);self.app_patch.start()
        self.settings={'source':None,'vocal_mode':'guide','lyrics':'Keep my draft words',
                       'last_render':str(self.root/'data/jobs/old'), 'ui_version':2,'music_intent':'elevate'}
        self.write_settings()
        self.window=None

    def write_settings(self):
        (self.root/'state/settings.json').write_text(json.dumps(self.settings))

    def make_window(self):
        self.window=studio.Window();self.window.show();self.qt.processEvents()
        return self.window

    def tearDown(self):
        if self.window:
            self.window.timer.stop();self.window.deleteLater();self.qt.processEvents()
        self.app_patch.stop();self.temp.cleanup()

    def add_voice(self):
        folder=self.root/'data/voices/test';models=folder/'models';models.mkdir(parents=True)
        model=models/'voice.pth';index=models/'voice.index'
        model.touch();index.touch();(folder/'listen-test-model.wav').touch()
        (folder/'ui-training-report.json').write_text(json.dumps({'status':'complete','name':'My singer',
            'checkpoint':{'model':str(model),'index':str(index)}}))
        return model,index

    def test_lyrics_visible_and_autosaved_without_loading_old_render(self):
        w=self.make_window()
        self.assertEqual(w.lyrics.toPlainText(),'Keep my draft words')
        self.assertTrue(w.lyrics.isVisible())
        self.assertFalse(w.advanced.isVisible())
        self.assertIsNone(w.result)
        w.lyrics.setPlainText('New phrase')
        saved=json.loads(w.settings_path.read_text())
        self.assertEqual(saved['lyrics'],'New phrase')

    def test_task_switch_keeps_words_and_selects_correct_engine(self):
        model,index=self.add_voice();w=self.make_window()
        w.choose_saved_voice(1)
        self.assertEqual(w.vocal_mode.currentData(),'my_voice')
        self.assertEqual(w.voice_model,model)
        self.assertEqual(w.voice_index,index)
        self.assertEqual(w.saved_voices.itemText(1),'My singer')
        w.change_voice.setChecked(True)
        self.assertEqual(w.vocal_mode.currentData(),'convert')
        self.assertFalse(w.lyrics.isVisible())
        self.assertTrue(w.dry_vocal.isVisible())
        self.assertIn('10-second',w.generate.text())
        w.new_lyrics.setChecked(True)
        self.assertTrue(w.lyrics.isVisible())
        self.assertEqual(w.lyrics.toPlainText(),'Keep my draft words')
        self.assertEqual(w.vocal_mode.currentData(),'my_voice')

    def test_restore_selected_model_never_silently_uses_generic_singer(self):
        model,index=self.add_voice()
        self.settings.update(voice_model=str(model),voice_index=str(index),voice_name='My singer')
        self.write_settings();w=self.make_window()
        self.assertEqual(w.vocal_mode.currentData(),'my_voice')
        self.assertEqual(w.saved_voices.currentText(),'My singer')
        self.assertTrue(w.listen_voice.isVisible())

    def test_generic_singer_does_not_replace_conversion_model_silently(self):
        self.add_voice();w=self.make_window();w.choose_saved_voice(1)
        w.change_voice.setChecked(True);w.choose_saved_voice(0)
        self.assertEqual(w.vocal_mode.currentData(),'convert')
        self.assertIsNone(w.voice_model)
        self.assertFalse(w.listen_voice.isVisible())
        w.new_lyrics.setChecked(True)
        self.assertEqual(w.vocal_mode.currentData(),'guide')

    def test_requests_route_lyrics_and_model_to_the_selected_task(self):
        model,index=self.add_voice();w=self.make_window();w.choose_saved_voice(1)
        audio=self.root/'melody.wav';audio.touch()
        with patch.object(studio,'probe',return_value=30):w.load_source(audio)
        with patch.object(studio.QProcess,'start'):
            w.begin()
            request=json.loads((w.job/'request.json').read_text())
            self.assertEqual(request['vocal_mode'],'my_voice')
            self.assertEqual(request['lyrics'],'Keep my draft words')
            self.assertEqual(request['voice_model'],str(model))
            w.process.deleteLater();w.process=None;w.timer.stop()
            w.change_voice.setChecked(True)
            w.begin()
            request=json.loads((w.job/'request.json').read_text())
            self.assertEqual(request['vocal_mode'],'convert')
            self.assertEqual(request['lyrics'],'')
            self.assertEqual(request['voice_model'],str(model))
            self.assertEqual(w.lyrics.toPlainText(),'Keep my draft words')
            w.process.deleteLater();w.process=None;w.timer.stop()

    def test_music_and_vocal_tabs_keep_separate_inputs_and_drafts(self):
        self.add_voice();w=self.make_window();w.choose_saved_voice(1)
        vocal=self.root/'vocal.wav';vocal.touch();music=self.root/'music.wav';music.touch()
        with patch.object(studio,'probe',return_value=90):w.load_source(vocal)
        w.smooth_pitch.setChecked(True)
        w.tabs.setCurrentIndex(1)
        self.assertIsNone(w.source)
        self.assertEqual(w.vocal_mode.currentData(),'instrumental')
        self.assertTrue(w.music_card.isVisible());self.assertFalse(w.vocal_card.isVisible())
        with patch.object(studio,'probe',return_value=90):w.load_source(music)
        w.music_style.setPlainText('Dreamy slow shoegaze')
        w.music_intent.setCurrentIndex(w.music_intent.findData('reimagine'))
        self.assertEqual(w.music_preserve.value(),3)
        settings=w.production_settings()
        self.assertEqual(settings['vocal_mode'],'instrumental')
        self.assertEqual(settings['style'],'Dreamy slow shoegaze')
        self.assertEqual(settings['voice_model'],'')
        self.assertFalse(settings['smooth_pitch_slips'])
        with patch.object(studio,'probe',return_value=90):w.tabs.setCurrentIndex(0)
        self.assertEqual(w.source,vocal)
        self.assertEqual(w.lyrics.toPlainText(),'Keep my draft words')
        self.assertTrue(w.smooth_pitch.isChecked())
        self.assertEqual(w.voice_model.name,'voice.pth')
        with patch.object(studio,'probe',return_value=90):w.tabs.setCurrentIndex(1)
        self.assertEqual(w.source,music)
        self.assertEqual(w.music_style.toPlainText(),'Dreamy slow shoegaze')
        with patch.object(studio.QProcess,'start'):
            w.begin()
            request=json.loads((w.job/'request.json').read_text())
            self.assertEqual(request['source'],str(music))
            self.assertEqual(request['vocal_mode'],'instrumental')
            self.assertEqual(request['style'],'Dreamy slow shoegaze')
            self.assertEqual(request['preservation'],.375)
            self.assertEqual(request['lyrics'],'')
            w.process.deleteLater();w.process=None;w.timer.stop()

    def test_tab_inputs_survive_restart_without_overwriting_lyrics(self):
        w=self.make_window()
        vocal=self.root/'vocal.wav';vocal.touch();music=self.root/'music.wav';music.touch()
        with patch.object(studio,'probe',return_value=90):w.load_source(vocal)
        w.change_voice.setChecked(True)
        w.tabs.setCurrentIndex(1)
        with patch.object(studio,'probe',return_value=90):w.load_source(music)
        w.music_style.setPlainText('Industrial rock');w.save_settings()
        w.deleteLater();self.qt.processEvents()
        with patch.object(studio,'probe',return_value=90):w=self.make_window()
        self.assertEqual(w.tabs.currentIndex(),1)
        self.assertEqual(w.source,music)
        self.assertEqual(w.vocal_mode.currentData(),'instrumental')
        self.assertEqual(w.music_style.toPlainText(),'Industrial rock')
        with patch.object(studio,'probe',return_value=90):w.tabs.setCurrentIndex(0)
        self.assertEqual(w.source,vocal)
        self.assertEqual(w.vocal_mode.currentData(),'convert')
        self.assertEqual(w.lyrics.toPlainText(),'Keep my draft words')

    def test_presets_and_tempo_key_survive_restart_without_leaking_to_vocals(self):
        w=self.make_window();w.tabs.setCurrentIndex(1)
        w.music_bpm.setValue(92);w.music_key.setCurrentIndex(w.music_key.findData('F# minor'))
        w.music_preserve.setValue(7)
        w.music_preset.setCurrentText('Shoegaze / dream rock')
        self.assertIn('shoegaze',w.music_style.toPlainText())
        self.assertEqual(w.music_preserve.value(),7)
        self.assertEqual(w.music_bpm.value(),92)
        w.save_settings();w.deleteLater();self.qt.processEvents()
        w=self.make_window()
        self.assertEqual(w.music_bpm.value(),92)
        self.assertEqual(w.music_key.currentData(),'F# minor')
        self.assertEqual(w.music_preset.currentText(),'Shoegaze / dream rock')
        self.assertEqual(w.production_settings()['bpm'],92)
        self.assertEqual(w.production_settings()['keyscale'],'F# minor')
        w.music_style.setPlainText('My own production description')
        self.assertEqual(w.music_preset.currentText(),'Custom')
        w.tabs.setCurrentIndex(0)
        self.assertNotIn('bpm',w.production_settings())
        self.assertFalse(w.another_take.isVisible())

    def test_another_take_changes_seed_keeps_settings_and_previous_audio(self):
        w=self.make_window();w.tabs.setCurrentIndex(1)
        source=self.root/'music.wav';source.touch()
        with patch.object(studio,'probe',return_value=30):w.load_source(source)
        w.music_bpm.setValue(100);w.music_key.setCurrentIndex(w.music_key.findData('A minor'))
        with patch.object(studio.QProcess,'start'):
            w.begin();first=w.job
            request=json.loads((first/'request.json').read_text())
            (first/'result.wav').write_bytes(b'keep prior take')
            (first/'report.json').write_text(json.dumps({'status':'complete','started_utc':'2026-01-01T00:00:00Z','audio':{'duration_seconds':10}}))
            w.process.deleteLater();w.process=None;w.timer.stop()
            w.begin(new_take=True)
            second=json.loads((w.job/'request.json').read_text())
            self.assertNotEqual(second['seed'],request['seed'])
            self.assertEqual(second['take_number'],request['take_number']+1)
            for field in ['bpm','keyscale','style','source','preservation','start_seconds','mode']:
                self.assertEqual(second[field],request[field])
            self.assertEqual((first/'result.wav').read_bytes(),b'keep prior take')
            w.refresh_history()
            self.assertGreater(w.history.findData(str(first)),0)
            w.process.deleteLater();w.process=None;w.timer.stop()

    def test_music_history_restores_take_without_clearing_vocal_model(self):
        model,_=self.add_voice();w=self.make_window();w.choose_saved_voice(1)
        w.tabs.setCurrentIndex(1)
        source=self.root/'music.wav';source.touch()
        job=self.root/'data/jobs/saved-music';job.mkdir(parents=True)
        request={**w.production_settings(),'source':str(source),'style':'Warm acoustic guitar',
                 'mode':'preview','start_seconds':0,'limit_seconds':600,'seed':987,'take_number':3,
                 'bpm':111,'keyscale':'D minor','production_preset':'Warm acoustic'}
        (job/'request.json').write_text(json.dumps(request))
        (job/'report.json').write_text(json.dumps({'status':'complete','started_utc':'2026-01-01T00:00:00Z',
            'elapsed_seconds':1,'audio':{'duration_seconds':10}}))
        (job/'result.wav').touch();(job/'original.wav').touch()
        w.refresh_history()
        with patch.object(studio,'probe',return_value=30):w.load_history(w.history.findData(str(job)))
        self.assertEqual(w.music_seed,987);self.assertEqual(w.music_take,3)
        self.assertEqual(w.music_bpm.value(),111);self.assertEqual(w.music_key.currentData(),'D minor')
        self.assertEqual(w.music_preset.currentText(),'Warm acoustic')
        self.assertEqual(w.voice_model,model)
        self.assertEqual(w.lyrics.toPlainText(),'Keep my draft words')

    def test_polish_has_no_ai_controls_and_preserves_vocal_settings(self):
        model,_=self.add_voice();w=self.make_window();w.choose_saved_voice(1)
        w.tabs.setCurrentIndex(1)
        w.music_bpm.setValue(130);w.music_key.setCurrentIndex(w.music_key.findData('D minor'))
        w.music_intent.setCurrentIndex(w.music_intent.findData('polish'))
        self.assertFalse(w.cover_options.isVisible())
        self.assertTrue(w.polish_help.isVisible())
        self.assertFalse(w.another_take.isVisible())
        self.assertIn('Polish original',w.generate.text())
        options=w.production_settings()
        self.assertEqual(options['music_process'],'polish')
        self.assertEqual(options['bpm'],0);self.assertEqual(options['keyscale'],'')
        self.assertEqual(options['voice_model'],'')
        self.assertEqual(w.voice_model,model)
        w.tabs.setCurrentIndex(0)
        self.assertEqual(w.lyrics.toPlainText(),'Keep my draft words')

    def test_polish_history_uses_matched_reference_and_keeps_cover_draft(self):
        w=self.make_window();w.tabs.setCurrentIndex(1)
        w.music_style.setPlainText('My cover description');w.music_bpm.setValue(110)
        source=self.root/'source.wav';source.touch();job=self.root/'data/jobs/polished';job.mkdir(parents=True)
        request={**w.production_settings(),'source':str(source),'music_process':'polish','style':'Gentle polish',
                 'preservation':1.,'mode':'preview','limit_seconds':600,'bpm':0,'keyscale':''}
        (job/'request.json').write_text(json.dumps(request))
        (job/'report.json').write_text(json.dumps({'status':'complete','music_process':'polish',
            'started_utc':'2026-01-01T00:00:00Z','elapsed_seconds':1,'audio':{'duration_seconds':10}}))
        for name in ['result.wav','original.wav','comparison-original.wav']:(job/name).touch()
        w.refresh_history()
        with patch.object(studio,'probe',return_value=30):w.load_history(w.history.findData(str(job)))
        self.assertEqual(w.reference,job/'comparison-original.wav')
        self.assertEqual(w.music_intent.currentData(),'polish')
        self.assertEqual(w.music_style.toPlainText(),'My cover description')
        self.assertEqual(w.music_bpm.value(),110)

    def test_timeout_recovers_previous_polish_from_export_hash(self):
        import hashlib
        from PySide6.QtCore import QProcess
        w=self.make_window();w.tabs.setCurrentIndex(1)
        source=self.root/'exported-polish.wav';source.write_bytes(b'completed original polish')
        original=self.root/'original.wav';original.touch()
        old=self.root/'data/jobs/earlier';old.mkdir(parents=True)
        (old/'result.wav').write_bytes(source.read_bytes());(old/'comparison-original.wav').touch()
        digest=hashlib.sha256(source.read_bytes()).hexdigest()
        (old/'request.json').write_text(json.dumps({'source':str(original),'vocal_mode':'instrumental','music_process':'polish'}))
        (old/'report.json').write_text(json.dumps({'status':'complete','music_process':'polish','output_sha256':digest,
            'started_utc':'2026-01-01T00:00:00Z','audio':{'duration_seconds':10}}))
        job=self.root/'data/jobs/stopped';job.mkdir()
        (job/'request.json').write_text(json.dumps({'source':str(source),'vocal_mode':'instrumental'}))
        (job/'report.json').write_text(json.dumps({'status':'timed_out','elapsed_seconds':2400,
             'source_sha256_before':digest,'message':'Time limit reached.'}))
        (job/'generation.log').write_text('[DiT] Step 1/8\n[DiT] Step 2/8\n[DiT] Step 3/8')
        with patch.object(studio,'probe',return_value=10):w.load_source(source)
        w.job=job;w.process=QProcess(w)
        with patch.object(w,'show_error'):w.worker_finished()
        self.assertEqual(w.result,old/'result.wav')
        self.assertEqual(w.reference,old/'comparison-original.wav')
        self.assertTrue(w.play_result.isEnabled());self.assertTrue(w.save.isEnabled())
        self.assertIn('step 3',w.status.text())
        self.assertGreater(w.history.findData(str(job)),0)
        with patch.object(w,'show_error') as error:w.load_history(w.history.findData(str(job)))
        self.assertTrue(error.called)
        self.assertEqual(w.result,old/'result.wav')

    def test_previous_audio_stays_available_while_new_render_runs(self):
        w=self.make_window();w.tabs.setCurrentIndex(1)
        source=self.root/'source.wav';source.touch()
        with patch.object(studio,'probe',return_value=10):w.load_source(source)
        prior=self.root/'previous.wav';prior.write_bytes(b'keep existing audio')
        w.result=prior;w.reference=source
        with patch.object(studio.QProcess,'start'):
            w.begin()
            self.assertEqual(w.result,prior)
            self.assertTrue(w.play_result.isEnabled())
            self.assertTrue(w.save.isEnabled())
            w.process.deleteLater();w.process=None;w.timer.stop()
        self.assertEqual(prior.read_bytes(),b'keep existing audio')

    def test_smoothing_is_optional_saved_and_sent_to_worker(self):
        self.add_voice();w=self.make_window();w.choose_saved_voice(1)
        self.assertTrue(w.smooth_pitch.isVisible())
        self.assertFalse(w.smooth_pitch.isChecked())
        w.smooth_pitch.setChecked(True)
        self.assertTrue(json.loads(w.settings_path.read_text())['smooth_pitch_slips'])
        audio=self.root/'melody.wav';audio.touch()
        with patch.object(studio,'probe',return_value=30):w.load_source(audio)
        with patch.object(studio.QProcess,'start'):
            w.begin()
            self.assertTrue(json.loads((w.job/'request.json').read_text())['smooth_pitch_slips'])
            w.process.deleteLater();w.process=None;w.timer.stop()
        with patch.object(w,'save_settings'):w.restore_voice_settings({'vocal_mode':'convert','smooth_pitch_slips':True})
        self.assertTrue(w.smooth_pitch.isChecked())

    def test_entire_track_choice_is_visible_without_more_options(self):
        w=self.make_window()
        self.assertFalse(w.advanced.isVisible())
        self.assertFalse(w.timing_card.isVisible())
        w.more_options.setChecked(True)
        self.assertTrue(w.timing_card.isVisible())
        w.more_options.setChecked(False)
        self.assertFalse(w.timing_card.isVisible())
        self.assertTrue(w.full.isVisible())
        self.assertTrue(w.preview.isVisible())
        w.full.setChecked(True)
        self.assertIn('entire input',w.generate.text())
        self.assertEqual(w.limit.value(),40)
        w.change_voice.setChecked(True)
        self.assertIn('entire input',w.generate.text())
        w.preview.setChecked(True)
        self.assertEqual(w.preview.text(),'10-second test')
        self.assertIn('10-second',w.generate.text())

    def test_old_full_song_settings_migrate_to_short_test(self):
        self.settings.update(ui_version=1,mode='full',limit_minutes=5)
        self.write_settings();w=self.make_window()
        self.assertTrue(w.preview.isChecked())
        self.assertEqual(w.limit.value(),10)
        self.assertEqual(w.preserve.value(),3)

if __name__=='__main__':unittest.main()
