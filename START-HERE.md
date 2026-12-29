# Local Music Studio — start here

This project contains the complete public application source, development tools,
tests, and documentation. The offline installer is available on GitHub Releases
and in the local colleague folder’s ignored `dist/` directory. App release: **0.3.3**.

## Try it as a musician

1. Use **Linux Mint 22 / Ubuntu 24.04, Intel/AMD x86-64**. Windows, macOS and ARM
   builds are not provided. Allow 6 GB for installation, plus the installer and
   space for your recordings and generated work.
2. Download the installer from [GitHub Releases](https://github.com/idealiner/local-music-studio/releases/tag/v0.3.3).
   Download all four parts, `parts.json` and `reassemble-installer.py` together.
   Run `python3 reassemble-installer.py` in that folder. If you received the complete
   colleague folder directly, its `dist/` already contains the assembled installer.
   Check `VERIFICATION.json` for this build’s completed checks.
3. Right-click `LocalMusicStudio-0.3.3-Linux-x86_64.run`, enable execution in
   Properties → Permissions, then run it. Detailed steps are in the release’s `START-HERE.txt` (also in local `dist/`).
4. Open **Local Music Studio (Offline)** from the applications menu.
5. Start with a short test using audio you have permission to use. To use your own
   singing voice, choose **Train a new voice…** and provide a clean solo recording.

Installation includes the public base models and CPU software. It needs no account,
administrator password or model download. The desktop must permit the app's
offline isolation; startup stops if that protection is unavailable.

The installer starts with no previous user's recordings, personal voices, settings
or results. Your work stays in your own installation. CPU processing can be slow.
Quality is experimental; test a short section before processing a whole track.

## Open the code in VS Code

Open `local-music-studio.code-workspace` or choose **File → Open Folder** and select
this folder. Follow [development setup](docs/DEVELOPMENT.md). The installer and the
source checkout are separate installations: a fresh checkout needs configured
local engines before it can process audio.

## Share or publish

Send colleagues this entire folder, or send just the installer, its checksum and
its guide from `dist/`. A source-only ZIP is also supplied in `dist/`.

For GitHub, push the source repository and keep `dist/` out of Git. Follow
[publishing instructions](docs/GITHUB.md), including the helper for splitting a
large installer into release assets. The public repository is [idealiner/local-music-studio](https://github.com/idealiner/local-music-studio).

Further reading: [user guide](README.md), [architecture](docs/ARCHITECTURE.md),
[third-party licenses](THIRD_PARTY.md), and [privacy boundaries](SECURITY.md).
