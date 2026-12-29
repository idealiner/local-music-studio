# Project map

| Area | Main files | Purpose |
| --- | --- | --- |
| Desktop UI | `app.py`, `training_dialog.py` | Vocals, music, histories, controls, voice training |
| Offline controller | `worker.py`, `launch.sh`, `config.py` | Validate work, isolate processes, manage deadlines and engines |
| Voice processing | `voice_engine.py`, `pitch_smoothing.py`, `artifact_reduction.py` | RVC conversion and optional tracking/artifact controls |
| Optional cleanup | `cleanup_reuse.py`, `cleanup_engine.py`, `final_cleanup.py`, `restoration.py` | Reuse saved vocal stems, create a separate finishing result |
| Original polishing | `polish.py` | Deterministic local EQ/dynamics without regeneration |
| Saved progress | `checkpoints.py`, `render_recovery.py`, `engine/` | Integrity checks, native CPU patch, stop/resume and playable steps |
| Training | `training/` | Shared CPU training controller and bounded budgets |
| Release packaging | `packaging/`, `build_source.py`, `tools/` | Offline installer, privacy/source exports and GitHub release splitting |
| Tests | `test_*.py`, `tools/test_*.py` | Synthetic/mocked UI, audio, workflow and release-helper checks |

Generated `state/` holds private settings and caches; `data/jobs/` holds saved
audio and resumable work; `data/voices/` holds recordings and personal trained
voices. These folders are created on use and excluded from Git and public source
exports. `dist/` contains local distribution artifacts and is also ignored.

Third-party engines and models are not vendored into source. Their pinned source
references, compatible layouts and licenses are documented in `README.md`,
`THIRD_PARTY.md` and `engine/README.md`. The offline installer contains the public
runtime assets needed to try the application without building those components.
