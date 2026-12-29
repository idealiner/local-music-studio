"""Offline job controller. No network clients, model downloads or shell commands."""
import argparse
import audioop
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import socket
import shutil
import subprocess
import sys
import time
import wave

from config import APP, ACE_ROOT as BASE, RVC_ROOT, CPU_ENV, DEMUCS_REPO, tool, engine_tool, ENGINE_PATH, BUNDLE_LIBS, IS_WINDOWS, worker_python, rvc_python, script_arguments
MODELS = ["Qwen3-Embedding-0.6B-Q8_0.gguf", "acestep-v15-turbo-Q4_K_M.gguf", "vae-BF16.gguf"]
from music_controls import validate_music_controls
from checkpoints import prepare_checkpoints, saved_steps, resumable
from render_recovery import generation_progress
from lms_files import publish
cancelled = False


def offline_check():
    if IS_WINDOWS:
        from windows_security import offline_check as windows_offline
        return windows_offline()
    interfaces = socket.if_nameindex()
    if not interfaces or any(name != "lo" for _, name in interfaces):
        raise RuntimeError("Offline protection is not active. Open the app using its launcher.")
    try:
        with socket.socket() as sock:
            sock.settimeout(1)
            error = sock.connect_ex(("1.1.1.1", 443))
    except OSError as error:
        raise RuntimeError("Offline protection could not be verified. Use the app launcher.") from error
    if error != 101:
        raise RuntimeError("Offline protection is not active. Open the app using its launcher.")
    return {"interfaces": interfaces, "outbound_connect_errno": error}


def write_json(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2))
    publish(temporary,path)


def emit(**data):
    print(json.dumps(data), flush=True)


def stop_handler(*_):
    global cancelled
    cancelled = True


def check_deadline(deadline):
    if cancelled:
        raise InterruptedError("Render cancelled. Your original is unchanged.")
    if deadline is not None and time.monotonic() >= deadline:
        raise TimeoutError("The time limit was reached. Completed AI steps are kept. Choose Resume saved run to continue.")


def stop_process(process):
    if IS_WINDOWS:
        if process.poll() is None:
            process.terminate()
            try:process.wait(timeout=2)
            except subprocess.TimeoutExpired:process.kill();process.wait()
        return
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=2)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()


def run_command(command, log, deadline, on_tick=None):
    if IS_WINDOWS:
        from windows_process import WindowsProcess
        process=WindowsProcess(command,log)
    else:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log,
                                   stderr=subprocess.STDOUT, start_new_session=True)
    try:
        while process.poll() is None:
            check_deadline(deadline)
            if on_tick:
                on_tick()
            time.sleep(0.2)
        check_deadline(deadline)
        if process.returncode:
            raise RuntimeError("The audio engine could not complete this render. See processing details.")
    finally:
        stop_process(process)


def file_hash(path, deadline):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            check_deadline(deadline)
            digest.update(block)
    return digest.hexdigest()


def validate_request(request):
    validate_music_controls(request)
    process=request.get('music_process','cover')
    if process not in ('cover','polish'):raise ValueError('Choose Polish the original or an AI cover.')
    if process=='polish' and (request.get('vocal_mode','instrumental')!='instrumental' or request.get('bpm',0) or request.get('keyscale','')):
        raise ValueError('Polish preserves the existing performance; tempo/key and voice conversion are unused.')
    source = Path(request["source"]).expanduser().resolve(strict=True)
    if not source.is_file():
        raise ValueError("Choose a local audio file.")
    style = str(request.get('style','')).strip()
    if process=='polish':style='Gentle polish of the original performance'
    if request.get('vocal_mode')=='convert' and not style:
        style='Existing vocal conversion'
    if not style or len(style) > 6000:
        raise ValueError("Enter a production style (up to 6,000 characters).")
    strength = float(request["preservation"])
    start = float(request.get("start_seconds", 0))
    limit = None if request.get("limit_seconds") is None else int(request["limit_seconds"])
    if not math.isfinite(strength) or not 0 <= strength <= 1:
        raise ValueError("Preservation must be between 0 and 100%.")
    if not math.isfinite(start) or start < 0 or (limit is not None and not 60 <= limit <= 604800):
        raise ValueError("Invalid preview start or time limit.")
    if request["mode"] not in ("preview", "full"):
        raise ValueError("Choose preview or full demo.")
    vocal_mode = request.get('vocal_mode', 'instrumental')
    if vocal_mode not in ('instrumental','guide','my_voice','convert'):
        raise ValueError('Choose a supported vocal mode.')
    if vocal_mode in ('guide','my_voice') and not str(request.get('lyrics','')).strip():
        raise ValueError('Enter the lyrics you want sung.')
    if len(str(request.get('lyrics',''))) > 10000:
        raise ValueError('Lyrics must be under 10,000 characters.')
    if not isinstance(request.get('smooth_pitch_slips',False),bool):
        raise ValueError('Smooth pitch slips must be on or off.')
    if not isinstance(request.get('reduce_voice_artifacts',False),bool):
        raise ValueError('Reduce voice artifacts must be on or off.')
    if request.get('reduce_voice_artifacts') and vocal_mode not in ('my_voice','convert'):
        raise ValueError('Artifact reduction requires conversion with a selected voice model.')
    if request.get('cleanup_strength','gentle') not in ('gentle','strong'):
        raise ValueError('Choose Gentle or Strong cleanup.')
    if not isinstance(request.get('final_voice_cleanup',False),bool):
        raise ValueError('Final cleanup must be on or off.')
    if request.get('final_voice_cleanup') and vocal_mode not in ('my_voice','convert'):
        raise ValueError('Final cleanup requires a selected voice model.')
    if not -12 <= int(request.get('voice_pitch',0)) <= 12:
        raise ValueError('Voice pitch must be between -12 and +12 semitones.')
    return source, style, strength, start, limit


def make_caption(style, strength, vocal_mode='instrumental'):
    if strength >= 0.625:
        instruction = ("Preserve the source guitar riff notes, melodic contour, register, rhythm, "
                       "groove, tempo, key and section order as closely as possible. "
                       "Keep the original riff recognizable. ")
    elif strength >= 0.375:
        instruction = "Use the source riffs, groove and song structure as the foundation. "
    else:
        instruction = "Creatively reinterpret the source demo in the requested production style. "
    if vocal_mode == 'instrumental':
        return "Instrumental music production. " + instruction + style + ". No vocals."
    return ("Song with clear prominent lead singing. The singer begins immediately, with no instrumental intro. "
            + instruction + style + ". Sing the supplied lyrics clearly with a dry lead vocal.")


def voice_command(job):
    if IS_WINDOWS:
        return [worker_python(),*script_arguments(APP/'windows_engine.py','voice',job)]
    repo_mount=['--ro-bind',str(DEMUCS_REPO),str(DEMUCS_REPO)] if DEMUCS_REPO.is_dir() else []
    return [tool('bwrap'),'--unshare-net','--unshare-pid','--die-with-parent',
        '--ro-bind','/','/','--proc','/proc','--dev','/dev','--tmpfs','/tmp','--tmpfs','/home',
        '--tmpfs','/root','--tmpfs','/run','--tmpfs','/mnt','--tmpfs','/media',
        '--dir',str(RVC_ROOT/'models'),'--ro-bind',str(RVC_ROOT/'rvc'),str(RVC_ROOT/'rvc'),
        '--ro-bind',str(RVC_ROOT/'venv'),str(RVC_ROOT/'venv'),
        '--ro-bind',str(RVC_ROOT/'models/rmvpe.pt'),str(RVC_ROOT/'models/rmvpe.pt'),
        '--ro-bind',str(CPU_ENV),str(CPU_ENV),*repo_mount,
        '--ro-bind',str(APP/'voice_engine.py'),'/tmp/voice_engine.py',
        '--ro-bind',str(APP/'pitch_smoothing.py'),'/tmp/pitch_smoothing.py',
        '--ro-bind',str(APP/'artifact_reduction.py'),'/tmp/artifact_reduction.py',
        '--ro-bind',str(APP/'final_cleanup.py'),'/tmp/final_cleanup.py',
        '--ro-bind',str(APP/'restoration.py'),'/tmp/restoration.py',
        '--dir',str(job.parent),'--bind',str(job),str(job),'--chdir',str(RVC_ROOT/'rvc'),
        '--clearenv','--setenv','PATH',ENGINE_PATH,'--setenv','HOME','/tmp','--setenv','LANG','C.UTF-8',
        '--setenv','LD_LIBRARY_PATH',BUNDLE_LIBS,'--setenv','LMS_JOB',str(job),'--setenv','LMS_RVC_ROOT',str(RVC_ROOT),
        '--setenv','LMS_DEMUCS_REPO',str(DEMUCS_REPO),'--setenv','CUDA_VISIBLE_DEVICES','',
        '--setenv','RVC_CUDA_GRAPH','0','--setenv','HF_HUB_OFFLINE','1','--setenv','TRANSFORMERS_OFFLINE','1',
        '--setenv','HF_HUB_DISABLE_TELEMETRY','1','--setenv','OMP_NUM_THREADS','6',
        '--setenv','MKL_NUM_THREADS','6','--setenv','OPENBLAS_NUM_THREADS','6',
        '--setenv','NUMBA_CACHE_DIR',str(job/'cache/numba'),'--setenv','XDG_CACHE_HOME',str(job/'cache'),
        engine_tool('prlimit'),'--as=19327352832','--',str(RVC_ROOT/'venv/bin/python'),'-u','/tmp/voice_engine.py']


def native_command(job):
    production=json.loads((job/'production.json').read_text())
    reference=[] if float(production.get('audio_cover_strength',.5))==0 else ['--src-audio',str(job/'original.wav')]
    engine = [str(BASE / ("native/checkpoint-engine/ace-synth.exe" if IS_WINDOWS else "native/checkpoint-engine/ace-synth")), *reference,
              "--request", str(job / "production.json"), "--embedding", str(BASE / "models" / MODELS[0]),
              "--dit", str(BASE / "models" / MODELS[1]), "--vae", str(BASE / "models" / MODELS[2]), "--wav"]
    if IS_WINDOWS:
        os.environ.update({'LMS_CHECKPOINT_DIR':str(job/'checkpoints'),'GGML_BACKEND':'CPU','OMP_NUM_THREADS':'6'})
        return engine
    return [tool("bwrap"), "--unshare-net", "--unshare-pid", "--die-with-parent",
            "--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev",
            "--tmpfs", "/tmp", "--tmpfs", "/home", "--tmpfs", "/root", "--tmpfs", "/run",
            "--tmpfs", "/media", "--tmpfs", "/mnt", "--dir", str(BASE),
            "--ro-bind", str(BASE / "models"), str(BASE / "models"),
            "--ro-bind", str(BASE / "native"), str(BASE / "native"),
            "--dir", str(job.parent), "--bind", str(job), str(job),
            "--chdir", str(job), "--clearenv", "--setenv", "PATH", ENGINE_PATH,
            "--setenv", "HOME", "/tmp", "--setenv", "LANG", "C.UTF-8",
            "--setenv", "LMS_CHECKPOINT_DIR", str(job/"checkpoints"),
            "--setenv", "LD_LIBRARY_PATH", str(BASE / "native/checkpoint-engine")+(":"+BUNDLE_LIBS if BUNDLE_LIBS else ""),
            "--setenv", "GGML_BACKEND", "CPU", "--setenv", "OMP_NUM_THREADS", "6",
            engine_tool("prlimit"), "--as=19327352832", "--core=0", "--", *engine]


def phase_from_log(text):
    if "[Checkpoint]" in text:return generation_progress(text)["phase"]
    if "[VAE] Tiled decode" in text or "[VAE] Graph:" in text:
        return "Building the final audio…"
    import re
    steps = re.findall(r"\[DiT\] Step (\d+)/8", text)
    if steps:
        return f"Producing your arrangement · step {steps[-1]} of 8"
    if "[VAE-Enc]" in text:
        return "Preparing your demo…"
    return "Loading local models…"


def validate_audio(path, expected):
    total_energy = count = peak = 0
    with wave.open(str(path), "rb") as audio:
        duration = audio.getnframes() / audio.getframerate()
        if audio.getnchannels() != 2 or audio.getframerate() != 48000 or audio.getsampwidth() != 2:
            raise RuntimeError("The engine produced an unexpected audio format.")
        if abs(duration - expected) > 0.12:
            raise RuntimeError("The output duration does not match your selected section.")
        while frames := audio.readframes(65536):
            n = len(frames) // 2
            total_energy += audioop.rms(frames, 2) ** 2 * n
            count += n
            peak = max(peak, audioop.max(frames, 2))
    if not count or total_energy <= 0:
        raise RuntimeError("The engine produced silent audio.")
    return {"duration_seconds": duration, "sample_rate": 48000, "channels": 2,
            "rms_dbfs": 20 * math.log10(math.sqrt(total_energy / count) / 32768), "peak": peak / 32768}


def run_job(job, resume=False):
    try:saved_cleanup=json.loads((job/'request.json').read_text()).get('cleanup_from_job')
    except (OSError,ValueError):saved_cleanup=None
    if saved_cleanup:
        from cleanup_reuse import run_saved_cleanup
        return run_saved_cleanup(job,sys.modules[__name__])
    started = time.monotonic()
    report = {"status": "failed", "address_space_limit_gib": 18,
              "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    try:
        report["offline_protection"] = offline_check()
        request = json.loads((job / "request.json").read_text())
        source, style, strength, start, limit = validate_request(request)
        deadline = started + limit if limit is not None else None
        report["limit_seconds"] = limit
        vocal_mode = request.get('vocal_mode','instrumental')
        polish_mode=request.get('music_process','cover')=='polish'
        report['music_process']='polish' if polish_mode else 'cover'
        needs_voice = vocal_mode in ('my_voice','convert')
        required = [] if vocal_mode == 'convert' or polish_mode else [BASE / ("native/checkpoint-engine/ace-synth.exe" if IS_WINDOWS else "native/checkpoint-engine/ace-synth"), *(BASE / "models" / n for n in MODELS)]
        if needs_voice:
            required += [(CPU_ENV/'python.exe' if IS_WINDOWS else RVC_ROOT/'venv/bin/python'),RVC_ROOT/'models/rmvpe.pt',RVC_ROOT/'rvc/infer/hubert.py']
            if not request.get('dry_vocal',False) or vocal_mode != 'convert':
                required += [DEMUCS_REPO/'955717e8-8726e21a.th']
            model = Path(request.get('voice_model','')).expanduser()
            if not model.is_file() or model.suffix.lower() != '.pth' or model.stat().st_size > 512*1024**2:
                raise ValueError('Select your trained RVC v2 .pth model (under 512 MB). No other voice will be substituted.')
            shutil.copyfile(model,job/'voice.pth')
            if request.get('voice_index'):
                index = Path(request['voice_index']).expanduser()
                if not index.is_file() or index.suffix.lower() != '.index' or index.stat().st_size > 1024**3:
                    raise ValueError('Select a valid local .index file under 1 GB, or leave it blank.')
                shutil.copyfile(index,job/'voice.index')
            (job/'cache').mkdir(exist_ok=True)
        for path in required:
            if not path.is_file():
                raise RuntimeError("A local model file is missing. No download was attempted.")
        emit(phase="Checking your demo…")
        report["source_sha256_before"] = file_hash(source, deadline)
        if resume:
            previous=json.loads((job/'report.json').read_text()) if (job/'report.json').exists() else {}
            if previous.get('source_sha256_before') and previous['source_sha256_before']!=report['source_sha256_before']:
                raise ValueError('The original audio has changed. This saved run was kept; choose a new take.')
            report['resumed']=True
            report['prior_elapsed_seconds']=previous.get('prior_elapsed_seconds',0)+previous.get('elapsed_seconds',0)
        if request["mode"] == "full":
            start = 0
        command = [tool("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                   "-protocol_whitelist", "file,pipe"]
        if start:
            command += ["-ss", str(start)]
        command += ["-i", str(source)]
        if request["mode"] == "preview":
            command += ["-t", "20" if vocal_mode in ('guide','my_voice') else "10"]
        else:
            # Bound temporary audio even if a caller bypasses the GUI's duration check.
            command += ["-t", "601"]
        command += ["-vn", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(job / "original.wav")]
        if not resume or not (job/'original.wav').is_file():
            with (job / "conversion.log").open("w") as log:
                run_command(command, log, min(deadline or float('inf'), time.monotonic() + 120))
        with wave.open(str(job / "original.wav")) as audio:
            duration = audio.getnframes() / audio.getframerate()
        if duration < 1 or duration > 600:
            raise ValueError("Choose a section of at least one second. Full demos are limited to 10 minutes.")
        if polish_mode:
            from polish import polish_audio
            report['input_duration_seconds']=duration
            write_json(job/'report.json',{**report,'status':'running'})
            emit(phase='Polishing the original audio · keeping notes and timing…')
            output=job/'polished.wav'
            report['polish']=polish_audio(job/'original.wav',output,deadline,run_command)
        else:
            production = {"caption": make_caption(style, strength, vocal_mode),
                          "lyrics": "[Instrumental]" if vocal_mode == 'instrumental' else "" if vocal_mode == 'convert' else str(request.get('lyrics','')),
                          "duration": duration, "seed": request.get("seed",20261114), "batch_size": 1,
                          "bpm":request.get("bpm",0),"keyscale":request.get("keyscale",""),
                          "inference_steps": 8, "audio_cover_strength": strength}
            if request.get('bpm') or request.get('keyscale'):
                production['caption']=production['caption'].replace('groove, tempo, key and section order','groove and section order')
                if request.get('bpm'):production['caption']+=f" Target tempo: {request['bpm']} BPM."
                if request.get('keyscale'):production['caption']+=f" Target musical key: {request['keyscale']}."
            report.update(seed=production['seed'],bpm=production['bpm'],keyscale=production['keyscale'],take_number=request.get('take_number'))
            if vocal_mode != 'instrumental':
                production['vocal_language']=str(request.get('vocal_language','en'))
            write_json(job / "production.json", production)
            report["input_duration_seconds"] = duration
            write_json(job / "report.json", {**report, "status": "running"})
            emit(phase="Loading local models…" if vocal_mode != 'convert' else "Preparing voice conversion…")
            last_emit = [0]
            def tick():
                if time.monotonic() - last_emit[0] >= 1:
                    text = (job / "generation.log").read_text(errors="replace")
                    progress={**generation_progress(text),'elapsed_seconds':time.monotonic()-started}
                    write_json(job/'progress.json',progress)
                    steps=saved_steps(job)
                    phase=phase_from_log(text)
                    if steps:phase+=f" · saved step {steps[-1]['step']}/8"
                    emit(phase=phase, elapsed_seconds=progress['elapsed_seconds'],saved_steps=steps)
                    last_emit[0] = time.monotonic()
            if vocal_mode != 'convert':
                prepare_checkpoints(job,production,[BASE/'models'/n for n in MODELS],
                                    BASE/'native/checkpoint-engine/ace-synth',lambda p:file_hash(p,deadline))
                with (job / "generation.log").open("a" if resume else "w") as log:
                    run_command(native_command(job), log, deadline, tick)
            output = job / "production0.wav"
            if needs_voice:
                def voice_tick():
                    if time.monotonic()-last_emit[0] >= 1:
                        text=(job/'voice.log').read_text(errors='replace')
                        phase='Loading local voice tools…'
                        if 'VOICE: separating' in text:phase='Separating singing from the backing…'
                        if 'VOICE: converting' in text:phase='Converting with your selected voice model…'
                        if 'VOICE: combining' in text:phase='Combining the singing and backing…'
                        if 'VOICE: final cleanup' in text:phase='Final cleanup · gentle fades on the vocal…'
                        emit(phase=phase);last_emit[0]=time.monotonic()
                try:
                    with (job/'voice.log').open('w') as log:
                        run_command(voice_command(job),log,deadline,voice_tick)
                except RuntimeError:
                    details=(job/'voice.log').read_text(errors='replace')
                    if 'No clear singing was found' in details:
                        raise ValueError('No clear singing was found in this preview. Use 0% guidance for fresh lyric generation, or choose a recording with an audible sung guide.') from None
                    if 'pitch-guided RVC v2' in details or 'Incomplete voice model weights' in details:
                        raise ValueError('The selected voice model is unsupported or incomplete. Choose a trained, pitch-guided RVC v2 .pth file.') from None
                    if 'Weights only load failed' in details:
                        raise ValueError('The voice file could not be opened with restricted tensor loading. Choose a trusted RVC v2 model; unsafe loading was not attempted.') from None
                    raise
                output=job/'production-voiced.wav'
                report['voice']=json.loads((job/'voice-report.json').read_text())
        report['vocal_mode']=vocal_mode
        report["audio"] = validate_audio(output, duration)
        output.rename(job / "result.wav")
        report["output_sha256"] = file_hash(job / "result.wav", deadline)
        report["original_unchanged"] = file_hash(source, deadline) == report["source_sha256_before"]
        report["status"] = "complete"
    except InterruptedError as error:
        report.update(status="cancelled", message=str(error))
    except TimeoutError as error:
        report.update(status="timed_out", message=str(error))
    except Exception as error:
        report.update(status="failed", message=str(error))
    finally:
        log=job/'generation.log'
        if log.exists():
            report['last_progress']=generation_progress(log.read_text(errors='replace'))
            report['last_progress']['elapsed_seconds']=time.monotonic()-started
            write_json(job/'progress.json',report['last_progress'])
        report['saved_steps']=saved_steps(job)
        report['resumable']=resumable(job)
        report["elapsed_seconds"] = time.monotonic() - started
        write_json(job / "report.json", report)
        emit(finished=True, report=report)
    return 0 if report["status"] == "complete" else 1


if __name__ == "__main__":
    os.umask(0o077)
    signal.signal(signal.SIGTERM, stop_handler)
    signal.signal(signal.SIGINT, stop_handler)
    if not IS_WINDOWS:ctypes.CDLL(None).prctl(1, signal.SIGTERM)
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--resume",action="store_true")
    args = parser.parse_args()
    job = args.job.resolve(strict=True)
    if not job.is_relative_to(APP / "data/jobs"):
        raise SystemExit("Invalid local job folder")
    raise SystemExit(run_job(job,args.resume))
