# CPU checkpoint engine

This is an MIT-licensed Local Music Studio extension to official ACE-Step native
engine v0.1.1, commit `47c0b50dd77b32a3dfc481586a7df8c20e6735aa`.
The pinned ggml submodule is `4d74a9a872510faeeb62eaf44e00b373160b3e57`.
No new model weights are required. The installed upstream binary is preserved.

Build prerequisites: git, CMake, a C++17 compiler and OpenMP. Obtain the matching
source from https://github.com/ace-step/acestep.vst3 and its pinned submodule.
Source retrieval needs internet once; inference, saving and resuming never do.
The app itself never downloads source code or models.

With a local checkout and ACE root configured in Local Music Studio:

```
python3 engine/build.py --source /path/to/acestep.vst3 --build /path/to/build
```

The script verifies the upstream commit and ggml revision, applies the included
patch, builds only the CPU engine, and installs to `native/checkpoint-engine/`.
The checkpoint format is deliberately limited to the app's single-item turbo,
no-CFG workflow. It stores Euler states and denoised estimates without pickle or
executable serialized objects. Reference tiles and states use exact length and
FNV checksums; the controller pins audio, request, engine and model SHA-256 hashes.
Each file is written to a temporary name, flushed, synchronized and renamed.

Limits: the current unfinished compute operation can be lost. Audio decoding is
restarted if interrupted. Previously published steps remain playable. Replacing
an engine or model rejects resume rather than silently changing a running take.
Tests also exercise `LMS_STOP_AFTER_STEP` and `LMS_STOP_AFTER_TILE` fault injection;
these variables are not passed by the normal app launcher.
