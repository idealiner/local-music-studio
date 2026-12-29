# Offline Linux installer

Target: Linux Mint 22 / Ubuntu 24.04, x86-64, glibc 2.39 or later, graphical desktop and permitted unprivileged user/network namespaces. Other distributions are not certified. No administrator password, pip, package-manager access or model download is needed. Python 3.12 for the installer is part of the target OS; the app carries its own interpreter, CPU libraries, FFmpeg, Bubblewrap and public base models. When available the installer uses the OS's Zenity dialogs; without Zenity it performs the same per-user installation and prints the installed location.

## Install and share

Share only `LocalMusicStudio-0.3.3-Linux-x86_64.run`, its checksum file, and `START-HERE.txt`. The source ZIP is optional. No existing working folder is needed.

1. Save the installer locally.
2. In Files, right-click it, choose Properties, then Permissions, and allow running the file as a program if needed.
3. Double-click and choose Run. Confirm installation if prompted.
4. Open **Local Music Studio (Offline)** from the applications menu.

The installer extracts into a new folder under `~/.local/share/local-music-studio/` and adds a per-user menu entry. It does not replace an existing app folder, recordings or trained models. Allow at least 6 GB free for the installed app, plus space for the downloaded installer and future audio/model outputs. A CPU-only workflow needs significant memory and time; test a short section before a full track.

Colleagues start with no recordings, trained singer, prompts or previous outputs. They can train their own model locally with the adjustable 10–120 minute training limit (25 minutes by default). The bundled public feature-extraction and training base weights are not the app owner's trained voice models.

The launcher blocks network access for the app and all descendants. If user namespaces are blocked by the target computer's security policy, startup stops rather than running online. Changes to an administrator's security policy are not performed by this installer.

## Build and audit

Run `packaging/build_installer.py --stage /path/to/new-stage --output /path/to/LocalMusicStudio-0.3.3-Linux-x86_64.run` with configured local engine paths. It uses only already installed software and assets. It never traverses app `data/`, `state/`, recordings, results, personal model folders, Git history or Python caches. Only the named public model files are allowed. Private home paths and the building user's identifier are checked before compression.

`BUNDLE_MANIFEST.json` lists every payload file with SHA-256 or an explicit symlink destination. Installation verifies it before publishing the application directory. The separate SHA-256 file detects download corruption; it is not a publisher signature.

Third-party license texts are retained in package metadata and `LICENSES/`. Model provenance and source locations are in `PUBLIC-MODELS.json`; native dependency source pointers and copyright notices are under `LICENSES/`. The app wrapper remains MIT, and bundled dependencies retain their own licenses.

For automated local validation, the installer accepts `--yes --destination /new/empty/path --home /temporary/test-home`. This requires no changes to the current user's app or menu.

Version 0.3.2 includes resumable AI covers, saved playable steps, selectable/no rendering time limit, original-audio polishing, production presets, tempo/key controls, another take, and the current offline voice/training interface. Training still has its own bounded limit.

Version 0.3.1 added the optional Reduce voice artifacts profile in Vocals: targeted octave repair, gentler voice blending and protection for breaths/consonants. No new model weights are needed.

For a source-only update, `repack_installer.py` can reuse a trusted prior installer. It requires that installer's SHA-256, verifies every extracted file, replaces only allowlisted public app source files, and audits the entire payload again before generating the new installer and checksum. Models and dependencies remain byte-for-byte unchanged. No installed user data is read or copied.

Version 0.3.2 adds Final cleanup with Gentle / Strong options, reference-informed fades, de-clicking, and spectral noise/burst reduction. Compatible saved conversions can be cleaned without repeating voice inference. Cleanup preserves the sample count; Strong can soften vocal texture. No additional dependencies or model weights are needed.

Version 0.3.3 packages the current separate cleanup workflow: convert first, listen, then optionally apply Gentle or Strong cleanup as a new saved result. Original conversions remain available. It retains compatibility with earlier inline-cleaned results when their raw caches are present. No additional dependencies or model weights are required.
