# Native Windows build

The native Windows port is available as [**0.4.0 beta 1**](https://github.com/idealiner/local-music-studio/releases/tag/v0.4.0-windows-beta.1). The stable Linux
0.3.3 release remains available. Windows builds are produced on GitHub's standard
Windows runner; no Linux, WSL, Docker or separately installed Python is required
to use the finished Windows package.

Target: 64-bit Windows 11 on an Intel/AMD processor with AVX2, a graphical desktop,
Windows Firewall enabled, and enough disk/RAM for CPU inference. The build runner
uses Windows Server 2022; that automated test is not a certification of every
Windows 11 computer or audio device. Manual Windows 11 setup/UAC and physical audio-device playback have not been tested. Windows ARM is not supported.

## Install

Download all Windows release parts, `parts.json`, `Reassemble-Windows.cmd` and
`Reassemble-Windows.ps1` into one folder. Double-click the `.cmd` file to verify and
assemble the ZIP. Extract the ZIP completely, then double-click `Install.cmd`.
No developer tools or external Python installation are needed. Allow disk space
for the downloaded parts, reconstructed ZIP, extracted folder and installed copy;
the duplicate downloads can be removed after successful installation.

Approve the Windows administrator prompt once. Setup installs the included,
Microsoft-signed C++ runtime and creates outbound block rules for this app's
bundled Python, audio tools and AI executable. It preserves an existing install
instead of replacing your saved work. Launch **Local Music Studio Windows Beta**
from the Start menu. Start with a short test; CPU processing can be slow.

The application and package are not code-signed by a commercial publisher; Windows
may display a downloaded/unsigned-program warning. Obtain the files only from this
project's release, and compare their provided checksums if needed.

## Privacy boundaries

The Windows app verifies its specific firewall rules and an actual denied network
connection before processing. It stops if protection cannot be verified. Model
stages run in Windows Job Objects that apply a combined 18-GiB memory ceiling and
terminate descendants when cancelled or when their controller exits.

Windows uses normal user-profile filesystem permissions. It does **not** reproduce
Linux Bubblewrap's separate filesystem namespace or hide other user-accessible
folders from the model processes. Use only trusted app code and trusted voice
models; restricted tensor loading remains mandatory. The installer contains public
base models only, with no personal recordings, trained voices, prompts or results.

Firewall setup applies only to the six bundled processing programs. It does not
disable the firewall, open ports or block other applications. Moving an installed
folder requires repairing those path-specific rules by running its `Install.cmd`.
Normal use requires no administrator privileges. Repair from an existing installed
folder preserves its `data/` and `state/`. Keep a separate backup of your own work.

## Developer build

Dispatch `.github/workflows/windows.yml` with `source_ref` set to `main` (or an explicit source commit). It assembles
a relocatable Python 3.12 runtime, fetches only the checksum-pinned public model
assets from this project's Linux release, compiles the pinned patched native CPU
engine with MSVC, and bundles FFmpeg and the Microsoft runtime with provenance.
Unit checks and real offline generation, voice-conversion, cleanup and synthetic-audio training tests run
before distribution packaging. Outputs are uploaded to a draft Windows beta
release for review; the workflow never makes that draft public automatically.
