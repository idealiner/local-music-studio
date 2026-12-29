# Privacy boundaries

The namespace details below describe Linux. The native Windows beta uses
verified per-program Windows Firewall blocks and kill-on-close Job Objects.
Windows does not hide the user filesystem from processing code. See
[Windows privacy boundaries](docs/WINDOWS.md#privacy-boundaries).


- The Linux launcher creates a network namespace with no external interface. The app checks it before enabling file processing and refuses an unprotected launch.
- Model subprocesses receive additional file isolation. They cannot browse normal home folders; their shared code/models are read-only and their selected job folder is writable.
- No backend automatically downloads a missing model. Local media tools are restricted to file/pipe protocols. There is no API key, remote inference endpoint, telemetry client, account or public server.
- Personal RVC checkpoints always use restricted tensor-only loading. The Demucs checkpoint is a separately verified, fixed public asset. Select models from your own training or another trusted source.
- Private settings, lyrics, inputs, models and generated files live in owner-only local directories. The source ZIP builder uses an allowlist instead of archiving the installed app folder.
- Model memory limits and cancellation remain active for singing stages. Rendering deadlines apply when a time limit is selected; No limit removes only that deadline.
- The training window and CLI share a 10–120 minute controller (25 minutes by default). The GUI adds a watchdog; cancellation kills the isolated process group. A checkpoint must match its atomic export's SHA-256 sidecar before the UI can select it. Stopped jobs never silently replace the selected voice.

This protects the app's own processes. Other software on the computer, including a sync client watching an export folder, is outside this app's isolation. Choose local, unsynced locations for private assets and exports. The app cannot establish that a selected voice model accurately represents a particular person.

When reporting a code problem publicly, omit recordings, voice models, indexes, private job reports and machine-specific settings. Use synthetic inputs or a description where possible.

- AI-cover checkpoints and per-step WAVs stay inside the private job directory. Saving uses temporary files and atomic publication; unfinished WAVs are not offered for playback. Request, converted source, engine and model identities are checked before continuing. No network fallback or model download is added by checkpointing. The unfinished compute operation may need repeating after a forced stop. Voice conversion follows generation and does not itself gain resumable training/inference checkpoints.
