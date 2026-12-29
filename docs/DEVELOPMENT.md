# Development setup

## Supported environment

The application targets Linux Mint 22 / Ubuntu 24.04 on Intel/AMD x86-64, with
Python **3.12** and working Bubblewrap user/network namespaces. Python 3.13 removes
`audioop`, which this release still uses. Opening the code in another OS's editor
does not make its Linux execution paths portable to that OS.

For a complete installation without configuring engines, use the offline installer
in `dist/`. For source development, install these system dependencies:

```sh
sudo apt install python3.12-venv bubblewrap util-linux coreutils ffmpeg zenity libxcb-cursor0
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
```

This development dependency setup needs internet/package access. It is separate
from offline installation and offline audio processing. A desktop X11/XWayland
session is required for the app's normal Qt launcher.

## Configure engines

The source repository deliberately contains no model weights or third-party
binary runtime. Obtain/configure compatible ACE-Step, RVC and Demucs components
using the layouts and pinned revisions in [the main guide](../README.md),
[third-party notices](../THIRD_PARTY.md), and [engine build guide](../engine/README.md).
The native checkpoint patch and build recipe are included; the upstream engines
and model weights retain their own licenses.

An installation made with the supplied installer already has compatible engines
and public models under its `engines/` folder and a Python environment under
`runtime/env/`. The bundled interpreter needs the namespace/runtime mapping made
by the installed `launch.sh`; it is not a general-purpose standalone virtualenv.
Use the installed app as-is for playing with the product, or follow the explicit
local engine setup in the main guide for editing and running source.

```sh
.venv/bin/python configure.py \
  --ace-root /path/to/ace-step \
  --qt-python /path/to/qt-venv/bin/python \
  --rvc-root /path/to/rvc \
  --cpu-env /path/to/shared-cpu-venv \
  --demucs-repo /path/to/demucs-models
./launch.sh
```

Add `--desktop` only when you want this checkout to create desktop/menu shortcuts.
Paths are stored in ignored `state/paths.json`; never commit that file.

## Tests and source exports

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s . -p 'test_*.py'
.venv/bin/python -m unittest discover -s tools -p 'test_*.py'
.venv/bin/python tools/check_public_source.py
.venv/bin/python build_source.py --output dist/local-music-studio-source.zip
```

The unit tests use temporary/synthetic inputs and mocks; they need no personal
voice or downloaded model. The polish tests need the system FFmpeg binary.
`requirements-dev.txt` covers unit-test dependencies, not the large production
engine environments. GitHub Actions runs these source checks; the full packaged
engine check is a separate local operation described in `packaging/README.md`.

VS Code includes tasks for these operations. Select `.venv/bin/python` as the
interpreter. The **Run offline app** task needs the engine configuration above.

## Build an offline installer

Follow [packaging instructions](../packaging/README.md). The builder collects only
allowlisted source and named public assets from configured local installations.
It also needs a complete local native dependency environment. No private `data/`
or `state/` folder belongs in an installer, source ZIP or public repository.
