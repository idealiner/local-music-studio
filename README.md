# Local Music Studio

**[Download the native Windows beta](https://github.com/idealiner/local-music-studio/releases/tag/v0.4.0-windows-beta.1)** — Windows 11 x64 / AVX2, with Python and engines bundled. See [Windows installation and privacy boundaries](docs/WINDOWS.md). No Linux or WSL required. Automated Windows Server 2022 checks passed; manual Windows 11 installation and audio-device checks remain pending.

**[Download Local Music Studio 0.3.3 for Linux](https://github.com/idealiner/local-music-studio/releases/tag/v0.3.3)**

The offline installer is supplied as four verified download parts. Download all
parts, `parts.json`, `reassemble-installer.py` and `START-HERE.txt` from the release,
then run `python3 reassemble-installer.py` in their download folder. This creates
the complete installer after checking its SHA-256. Follow `START-HERE.txt` to install.

**Stable Linux platform:** Linux Mint 22 / Ubuntu 24.04, Intel/AMD x86-64.
The Windows beta is linked above. No macOS or ARM installer is provided. Installation and audio processing work offline; allow
6 GB for the installed program plus space for downloads and your own work.


**Colleagues:** begin with [START-HERE.md](START-HERE.md) and the offline installer
in `dist/`. **Developers:** open `local-music-studio.code-workspace` in VS Code and
follow [development setup](docs/DEVELOPMENT.md). See [the project map](docs/ARCHITECTURE.md)
and [GitHub publishing guide](docs/GITHUB.md). Stable release: **0.3.3**, Linux x86-64; native Windows beta: **0.4.0 beta 1**.

The source repository includes no personal recordings, trained voices, model
weights or binary runtimes. The separately ignored `dist/` folder contains the
colleague-ready installer with public runtime assets.

A desktop app for Linux, with a native Windows beta, for **offline demo production and singing-voice conversion**. It uses an existing local ACE-Step CPU installation, with optional local RVC and Demucs engines. No account, web server, cloud inference or model downloader is included.

## What it does

- Load a demo and describe its production style.
- Control source/riff guidance, try a short preview, or process the full demo.
- Write lyrics and generate a sung guide using ACE-Step.
- Convert the guide to a **selected local RVC v2 voice model** and combine it with the backing.
- Convert singing already present in a mixed song, or process a dry vocal directly.
- Compare the original and result, recall saved renders, and export WAV audio.
- Set a hard time limit, cancel a render, and keep the original input unchanged.
- Create a bounded first CPU voice-training test with the **Train my voice…** button; a command-line adapter remains available too.

**A trained voice model is required for personal-voice conversion.** The AI-guide mode uses a generic generated singer. No voice is silently substituted when a selected model is missing. The voice in the selected model determines the result; the app does not verify a singer's identity. A WAV recording must first be trained into an RVC model.

This is generative reinterpretation rather than conventional mastering. Riff preservation is source guidance, not a note/timing lock. At 0%, the reference is omitted and fresh music is generated from text. Instrumental references can suppress new singing even when lyrics are supplied; the app reports this when no clear vocal is found. Existing-singing conversion retains the original backing through stem separation and does not regenerate its arrangement. Separation and conversion may introduce audible artifacts. A short test model is not a production-quality voice-clone claim.

## Shareable offline installer

The separately built Linux x86-64 installer bundles the app, CPU dependencies, audio tools and named public base models. It contains no personal recordings, trained singer models, prompts, settings, caches or outputs. Initial target: Linux Mint 22 / Ubuntu 24.04, glibc 2.39+, with permitted user/network namespaces. It installs per user, without root, package-manager access or network downloads. See [installation and build guide](packaging/README.md). Source ZIPs remain small and do not include the binary payload.

## Local setup

Target: Linux x86-64, Python 3.12, a desktop session, and working Bubblewrap user/network namespaces. Required system tools are `bwrap`, `prlimit`, `timeout`, `ffmpeg` and `ffplay`. Desktop launch error messages use `zenity`. Qt's X11 plugin needs the distribution's `libxcb-cursor0` library. These dependencies and the models must be installed separately before offline operation.

Create a GUI environment if one is not already available:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-gui.txt
```

Supply the ACE-Step native executable and CPU backend libraries in `native/`, plus these files in its `models/` directory:

```
Qwen3-Embedding-0.6B-Q8_0.gguf
acestep-v15-turbo-Q4_K_M.gguf
vae-BF16.gguf
```

See the [ACE-Step native backend](https://github.com/ace-step/acestep.vst3) and its own model setup documentation. The app does not download missing assets.

Configure the installed paths:

```sh
python3 configure.py \
  --ace-root /path/to/ace-step-installation \
  --qt-python /path/to/qt-environment/bin/python \
  --rvc-root /path/to/local-rvc-installation \
  --cpu-env /path/to/shared-cpu-environment \
  --demucs-repo /path/to/local-demucs-models \
  --desktop
./launch.sh
```

The voice-related options are optional for instrumental and generic-singing generation. For voice conversion, the tested RVC layout contains `rvc/` source, `venv/bin/python`, `rvc/assets/hubert_base/` and `models/rmvpe.pt`. The shared CPU environment must be visible at its original path when an RVC virtual environment uses it through a `.pth` file. A self-contained RVC environment can be used as `cpu_env` too.

The tested RVC source commit is `81eed5e8f68b6bed1789f682fe78cdd324495afc`. It provides a local Transformers-format HuBERT loader. This adapter supports **pitch-guided RVC v2** inference checkpoints at 32/40/48 kHz. Models are loaded with PyTorch's restricted `weights_only=True` loader, with no unsafe fallback.

Mixed-song conversion uses the local Demucs checkpoint `955717e8-8726e21a.th`. The adapter verifies its full SHA-256 before loading it: `8726e21a993978c7ba086d3872e7608d7d5bfca646ca4aca459ffda844faa8b4`. A dry-vocal conversion can skip separation. The built-in adapters use only existing local model repositories.

Machine paths are saved in **ignored `state/paths.json`**. The source code contains no personal installation paths. `LMS_ACE_ROOT`, `LMS_RVC_ROOT`, `LMS_CPU_ENV`, `LMS_QT_PYTHON` and `LMS_DEMUCS_REPO` can override paths for advanced setups.

## Vocals and Music / Cover tabs

The **Vocals** tab has two choices:

1. **Sing new lyrics to a melody reference - experimental.** Choose the reference audio, type a short phrase in the visible lyrics box, choose a singer by name, and press **Sing my lyrics - 20-second test**. The AI singer entry generates a generic singer; choosing a saved voice generates a guide and converts it with that exact trained model. This engine does not reliably lock new words to a reference melody: it can change the tune, retain old words or suppress singing. The UI says so. A successful render is not proof that the words were sung correctly.
2. **Change the voice - keep the existing words and melody.** Choose audio containing singing, choose a trained voice by name, and press **Change voice - 10-second test**. Mark isolated singing only when there are no instruments. This workflow converts the original performance; it does not use typed lyrics or generate new words. Humming stays humming, and an instrumental cannot gain lyrics through voice conversion. Vocal separation and conversion may introduce artifacts.

For the closest preservation of an exact melody and exact words, record a sung guide with those words and use **Change the voice**. RVC changes vocal timbre, not the words or composition. A short CPU training test produces a preliminary voice model, not a guaranteed studio-quality clone.

The voice list discovers completed local training jobs and selects their paired indexes automatically. **Voice test** plays the saved listening comparison for the selected model, without another render. **Train a new voice** opens training. Manual model/index import, pitch, production style, reference guidance, and voice import details live under **More options**; time limits, saved runs and saved AI steps are visible in the main window. The **10/20-second test** and **Entire track** choices are always visible directly above the processing button. Zero reference guidance omits the reference entirely and generates a new tune; higher guidance does not guarantee the supplied lyrics. Zero pitch shift retains the guide notes.

Short tests are the default when upgrading from the older UI. Full-input processing asks for confirmation and displays the input length and processing limit. A five-minute processing allowance is often insufficient for several minutes of generated music on a CPU. Processing time is not audio duration. Voice training has a separate 10–120 minute slider, defaulting to 25 minutes.

Draft lyrics save as they are typed and remain when switching tasks or restarting. Startup does not replace the draft with a previous render. Results show the requested words as **not a transcript**: the app does not run speech recognition or claim lyric verification. Compare using **Input** and **Result**, then save the WAV.

The **Music / Cover** tab restores full-demo arrangement and production. Choose a whole demo or mixed track, select **Elevate the production** (75% source guidance) or **Reimagine the piece** (37.5%), describe a style and adjust guidance as desired. Use a short test or process the entire track. This creates a new instrumental arrangement, not transparent mastering; original riffs and vocals can change or be removed. It does not promise preservation of the original sung voice. At 0% guidance, the reference is omitted entirely.

Each tab remembers its own input, section, length choice and processing limit, along with an in-session result for comparison. Vocal words, selected model, smoothing and music production settings survive tab switches and restarts. Saved results are filtered to the current tab. A running render prevents tab switching. Both tabs use the same offline engine and cancellation/time limits.

## Smooth pitch slips

The optional **Smooth pitch slips - keep natural vibrato** checkbox is visible when a trained voice is selected, in either task. It defaults off, saves with the user's settings and each render, and runs inside the same offline voice worker. It does not require new models or retraining.

The conservative filter processes RMVPE pitch before RVC fills unvoiced gaps. It repairs only isolated excursions larger than three semitones lasting at most 50 ms, with similar stable voiced context on both sides. It interpolates those frames in log-pitch rather than quantizing to notes or smoothing the whole track. Natural small vibrato, gradual slides, breaths and sustained note changes are left unchanged by the filter. Very fast intentional ornaments can resemble glitches, so compare a short test. This is not scale-based tuning and does not fix sustained detuning, inadequate training coverage or all conversion artifacts.

Private `pitch-tracks.npz` and `voice-report.json` record the raw/smoothed pitch and number of corrected frames. These diagnostics stay inside the render folder and are excluded from the public source package.

## Train your voice without Terminal

1. Click **Train a new voice…** beside the voice list. It is available in both tasks.
2. Give the voice a name and choose your clean solo-singing recording.
3. Optionally create a listening comparison. On the configured laptop, the existing local public sung-vowel sample is available; you can choose another separate singing sample instead.
4. Click **Start offline training**. The window shows the current stage, actual update counts and elapsed time against a selected **10–120 minute maximum** (25 minutes by default). The limit includes local checks, making the private copy, feature extraction, training and optional validation. Training uses up to ninety selected seconds and up to five passes at 25 minutes; a longer setting allows more passes (60 minutes allows twelve). The dataset still uses up to ninety seconds. Longer training does not guarantee better quality.
5. When a verified model is ready, its `.pth` and `.index` are selected automatically in the main app. The demo and lyrics stay in place. A result rendered with the previous model remains in Saved renders and is cleared from the current comparison to avoid mixing up voices.

**Cancel training** stops the engine. Closing an active training window asks whether to stop. Cancellation or failure keeps the existing model selected. If an integrity-checked checkpoint exists, **Use saved test checkpoint** lets you choose it explicitly as a partial test. The training and main rendering controls prevent simultaneous jobs in this app.

The training window's **Saved training results…** list reopens completed models and their listening comparisons without retraining. The display freezes at the reported completion time. An independent timer check reconciles an exited controller even if its completion notification is missed.

Recordings, names, models, logs and listening tests stay in unique owner-only folders under `data/voices/`. These folders are excluded from source distribution. The app's network protection covers the entire training workflow, and the model process receives additional network and file isolation. No new download or Terminal command is needed with the configured local assets.

The included [training guide](training/README.md) documents the same shared controller and optional CLI. It needs separately installed official base checkpoints on a fresh machine.

## Privacy and runtime

The launcher blocks external network access for the entire desktop app and its children. Startup refuses to run unless only loopback is present and outbound access fails. The model stages add separate network/PID isolation, hide personal home folders, mount shared software/models read-only and expose the current job folder for output. There is no online fallback.

Inputs are decoded locally. Every render uses a new owner-only folder under `data/jobs/`, with its selected source section, prompts, result, reports and optional vocal/backing stems. Settings and model paths are under owner-only `state/`. Neither directory belongs in a public repository. A source-file checksum is compared before and after successful processing. WAV export rejects overwriting the selected original.

Processing is CPU-only and uses an 18 GiB per-process address-space limit. Time limits include preparation, model loading, generation and decoding/conversion. The source preview is ten seconds for instrumentals/existing-vocal conversion and twenty seconds for newly generated singing. Preview time limits default to ten minutes, full-demo mode to forty; the user can choose 1 to 10,080 minutes (seven days), or 0 for No limit. Full inputs are limited to ten minutes of audio. Singing adds generation/separation/conversion work, so measure a short preview first. Tests on one laptop ranged from about one to three minutes for ten seconds of instrumental generation, with a 91-second instrumental taking about 33 minutes; these are not speed guarantees.

See [SECURITY.md](SECURITY.md) for the boundaries of the privacy protection.

## Source distribution

The app code is **MIT licensed**. Dependencies and model weights retain their own licenses; see [THIRD_PARTY.md](THIRD_PARTY.md). No external model weights, runtimes or recordings are distributed with the source.

Use `build_source.py` to create a clean, allowlisted source ZIP for GitHub. It includes code, documentation, licenses and tests. It excludes recordings, outputs, voice models, indexes, caches, machine settings and local dependencies. Its audit rejects personal home paths and forbidden media/model extensions.

```sh
python3 -m unittest -v test_worker.py test_training.py
# Optional Qt state tests, using your Qt-enabled Python environment:
python3 -m unittest -v test_training_dialog.py test_app.py test_pitch_smoothing.py
python3 build_source.py --output /path/to/local-music-studio-source.zip
```

Upload the unpacked source ZIP to your repository. Keep model assets and private recordings outside your published files.

The training window has a **Maximum time** slider in five-minute increments. The budget includes checks, preparation, training and optional listening. At most one training pass is allowed per five selected minutes; a run may finish earlier. The controller, isolated stages and UI watchdog all enforce the selected limit, with a hard upper bound of two hours. Each new run preserves older finished models. This slider is included in the app, source ZIP and 0.3.0 offline installer.

## Music presets, tempo/key, and another take

Music / Cover provides a production-preset list, an editable style description, Auto-or-manual tempo (1–300 BPM), and Auto-or-manual major/minor key. Selecting a preset changes only the description; editing that description switches the preset to Custom. These controls are saved locally and remain independent of the Vocals tab. Tempo/key are requests to the generator, not guaranteed time stretching/transposition; strong source guidance may retain the original musical properties.

**Produce music** renders the current take seed. **Create another take** preserves the current input, section, style and guidance while choosing a different local random seed and incrementing its take number. Previous completed audio remains in Saved results. Loading a saved music result restores its seed and tempo/key. Legacy renders without these fields use their original default seed and Auto tempo/key. There are no downloads, additional models or online calls. Each take is a separate CPU render, with the existing cancellation and processing deadline.

This update is included in the live app, updated source ZIP and 0.3.0 offline installer.

## Polish the original (no AI regeneration)

Music / Cover now has **Polish the original - keep notes and timing**, separate from **AI cover** and **Reimagine**. This deterministic path uses the existing local FFmpeg: a 25-Hz rumble filter, gentle broad EQ, light stereo-linked compression and delay-compensated peak protection. It does not load any music/voice models, generate notes, remove vocals, retune or stretch time. AI preset, tempo/key, riff guidance and another-take controls are hidden while polishing. Older AI-cover settings and vocal drafts remain available when switching back.

Prepared audio and output have the same frame count. A common loudness target (up to -18 LUFS, bounded by both versions' sample-peak headroom) is applied for a fair, audible comparison. **Input** plays `comparison-original.wav`; **Result** and WAV export use the polished result at that matched level. The untouched decoded section remains `original.wav`, and the selected source file is checksum-verified unchanged. EQ/dynamics can alter transients and waveform phase; this is performance-preserving processing, not a claim of bit-identical audio or exact mastering improvement. The original recording's tuning and playing are retained, including any original mistakes.

A short preview uses the same ten-second section as AI covers. Full-track mode and cancellation/deadlines remain available. All processing is inside the existing offline protection. This update is included in the app, source ZIP and 0.3.0 offline installer.

## Stopped AI renders and retained results

The patched CPU AI engine saves reference-encoding tiles, the completed encoded reference, and the actual diffusion state after every completed step. Checkpoints use atomic publication, checksums and a dependency identity tied to the original audio, settings, models and engine. A time limit applies to each running session; choose **0 / No limit** to run without a time cutoff. Stop still works. The current in-progress tile, step or audio decode may need repeating, but already published checkpoints remain.

Each completed AI step also gets a full-length playable WAV. These are rough denoised estimates, not separately finished songs, and may sound noisy or unstable early on. They are peak-limited and are produced before any personal-voice conversion. Decoding each step adds CPU time and disk use. The latent state is saved first, so a timeout during audio decoding keeps the resumable step even if its WAV is not ready. Partial temporary WAVs are never offered for playback. Resume recreates a missing latest-step WAV and continues the same seed/schedule.

Choose a saved step from the visible list, then **Result** to listen or **Save as** to export. This works while the next step runs. **Stop · keep progress** stops the active process; it keeps all completed checkpoints and audio. After a timeout, click **Resume saved run** with your chosen new session time limit. After reopening the app, choose **Resume available** in the visible saved-runs list first. Resume uses the saved run's source and production settings, regardless of current editing controls. Changing source bytes, model weights, the engine or production settings rejects continuation and preserves the saved files.

Runs made with the older engine cannot be resumed retroactively. Text-only progress logs are not checkpoints. Existing completed results and original recordings remain intact. Source for the engine extension and a reproducible build recipe are included under `engine/`; the original upstream engine remains installed alongside the patched engine. The 0.3.0 offline installer includes this checkpoint engine and the latest interface.

## Reduce voice artifacts

The Vocals tab includes an optional **Reduce voice artifacts · preserve vibrato** checkbox, using the locally compared C profile. It includes the existing brief-slip correction, repairs only bounded upward octave bursts up to 150 ms by an exact octave (retaining their modulation), reduces voice-index mixing to 45%, and restores the tracker's unvoiced frames so breath/consonant protection at 0.20 can work. Other voiced pitch frames are left alone; no scale snapping or global pitch smoothing is added. Fast intentional octave ornaments can resemble tracking errors, and gentler mixing can slightly reduce voice similarity, so compare a short test.

The older Smooth pitch slips control becomes inactive while this profile is enabled because its correction is included. Turning the new option off restores the regular conversion settings. The choice is saved locally, restored with saved renders, and excluded from instrumental music requests. All processing uses the existing offline isolation and tensor-only model loading. Exported copies use a voice-cleaner suffix. This option is included in the current app, updated source ZIP and 0.3.1 offline installer.

## Separate cleanup step

Voice conversion always saves the conversion without final cleanup. Listen to **Result** first. Under the player, **Optional · clean up this result after listening** appears when a saved voice conversion has the required local stems and pitch track. Choose **Gentle** or **Strong**, then **Apply cleanup · new copy**. The main conversion button always creates a conversion; it never silently switches to cleanup.

Cleanup uses saved vocal audio, not another model inference. Each attempt creates a new history entry and result, and **Before cleanup / After cleanup** compare the same section. **Save WAV as…** exports the selected result. Skipping cleanup leaves the conversion as-is. Trying another strength always uses the uncleaned parent conversion, never the preceding cleaned result. Missing caches stop cleanup rather than triggering a new conversion. Source, model and retained-result hashes are checked. No audio time is removed or shifted; no backing track is truncated.

Gentle uses conservative reference-informed fades for quiet gaps and short, reliable upward-octave mismatches. Uncertain estimates, sustained mismatches, intentional reference note changes and adjacent detections that would form a longer cut are left alone. Selected glitch regions are at most 120 ms with 10-ms fades; quiet gaps use 15-ms fades, with phrase guards. Automatic glitch muting has a small duration budget and can remove part of a syllable. Compare before keeping a result.

Strong adds local impulse de-clicking, a higher reference-informed gate threshold, and STFT noise reduction using reference-quiet intervals. It attenuates narrow harmonic bands around suspected upward-octave bursts, including clusters unsafe to mute wholesale. Noise reduction is capped at 12 dB, combined spectral attenuation at 18 dB. No bins are shifted and no notes are snapped. Strong can soften consonants, breaths or vocal texture. If no usable reference-quiet intervals exist, noise profiling is skipped explicitly.

Older inline-cleaned conversions can use the separate step when their raw vocal, backing and pitch caches remain available. The before-cleanup mix is reconstructed from those stems with the retained mix gains; the old result stays untouched. Previously saved separate cleanup results still resolve to their unprocessed parent. This workflow is included in the current app, source ZIP and 0.3.3 offline installer. The earlier 0.3.2 installer predates this separation.
