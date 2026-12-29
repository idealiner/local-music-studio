# Bounded offline voice-training test

This is a **pilot fine-tuning adapter**, not one-click production-quality voice cloning. It selects up to thirty three-second voiced segments distributed across a supplied recording, holds out a separate reference region, extracts local HuBERT and RMVPE features, and fine-tunes the upstream RVC v2 generator and discriminator for up to five epochs on the CPU. It uses one speaker, batch size one, and six CPU threads.

The actual upstream training loop, model architecture, losses and optimizers are used. The adapter replaces TensorBoard/image logging with local JSON metrics, uses a single-process data loader, and saves an atomic inference model every ten update batches. It retains resumable upstream G/D checkpoints after each epoch. The inference model and retrieval index are private voice assets.

## Prerequisites

Configure `rvc_root` and `cpu_env` using the app's `configure.py`. The tested RVC installation layout contains:

```
rvc-root/
  rvc/                    # upstream source and local assets/hubert_base/
  venv/bin/python         # CPU runtime
  models/rmvpe.pt
  models/pretrained_v2/f0G32k.pth
  models/pretrained_v2/f0D32k.pth
```

The adapter was tested with upstream RVC commit `81eed5e8f68b6bed1789f682fe78cdd324495afc`. That installation uses a local Transformers-format HuBERT model. Model/software installation is a separate setup step; this training helper has no downloader. Use the upstream project's documented assets and verify them before processing private audio.

The base checkpoints used by the pilot come from the RVC project's public asset repository, revision `e6d0c1a17da07c33557852f9dfa2bd44cc75737d`:

- [f0G32k.pth](https://huggingface.co/lj1995/VoiceConversionWebUI/blob/e6d0c1a17da07c33557852f9dfa2bd44cc75737d/pretrained_v2/f0G32k.pth), SHA-256 `2332611297b8d88c7436de8f17ef5f07a2119353e962cd93cda5806d59a1133d`.
- [f0D32k.pth](https://huggingface.co/lj1995/VoiceConversionWebUI/blob/e6d0c1a17da07c33557852f9dfa2bd44cc75737d/pretrained_v2/f0D32k.pth), SHA-256 `bd7134e7793674c85474d5145d2d982e3c5d8124fc7bb6c20f710ed65808fa8a`.

## Desktop app

Click **Train my voice…** in the main app, choose your recording, name the voice and click **Start offline training**. The selected 10–120 minute timer (25 minutes by default) includes setup and processing. An optional local singing input produces a before/after listening comparison. Completed, verified models and indexes are automatically selected for the next render; cancellation leaves your previous model selected. A saved partial checkpoint can be selected explicitly.

Each training job has a new private folder in `data/voices/`. The GUI uses the same controller below and adds a watchdog to stop a job at the time limit. No background service or online fallback is used.

## CLI

Use clean, dry singing by the intended target singer. Reverb, harmonies, multiple singers, distortion and instrumental bleed can reduce model quality. A short or mostly silent recording may be rejected. The tested pilot input was about six minutes; only ninety seconds were used for its first speed/quality test.

```
python3 training/run_test.py \
  --audio /path/to/target-singing.wav \
  --output /path/to/new-private-voice-test \
  --test-input /path/to/separate-singing-guide.wav
```

The output folder must be new. The separate test input is optional and is not used for training. If provided, up to twelve seconds are converted after training so you can compare a distinct input singer with the trained target model.

The whole processing run has the selected **10–120 minute hard limit**, default 25 minutes, with an 18 GiB address-space limit. The training stage also has an internal budget so it can leave time for validation. All audio processing runs in a separate network namespace; the original home folders are hidden, code and shared assets are read-only, and only the private output folder is writable. Restricted tensor-only checkpoint loading is enforced. No GPU, external inference endpoint or remote training is used.

## Results

- `models/voice-test-v1.pth`: inference model. Import it into the app's local voice-model picker.
- `models/voice-test-v1.index`: optional retrieval index derived from the selected recording.
- `models/model-info.json`: exact exported update count and checkpoint SHA-256 used to verify a completed atomic export.
- `ui-training-report.json`: controller status, total elapsed time, original-file check and verified model paths.
- `training-progress.json`, `training-run.json`: actual update count and epoch/time records.
- `dataset-report.json`: selected source timestamps and voiced fractions.
- `run-report.json`: network proof, processing times and result status.
- Listening comparison and a raw converted WAV, when a separate test input was supplied.

Only a listening comparison establishes whether this short test captured the intended voice acceptably. Five epochs on a small subset is not a trained-to-convergence quality claim. More training and better data may be needed; benchmark first on the machine you intend to use.

## Adjustable training time

The desktop slider and CLI `--minutes` accept 10–120 minutes in steps of five, default 25. The total deadline includes dataset preparation and optional listening. Training uses up to 90 seconds, with up to `minutes / 5` passes; 60 minutes permits 12 passes. Longer does not promise better quality. All subprocess deadlines and the GUI watchdog use the selected budget. Existing voice models remain intact; each run creates a new output folder.
