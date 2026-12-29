# Publish the project on GitHub

The public repository is [idealiner/local-music-studio](https://github.com/idealiner/local-music-studio).
Its source branch is `main`; downloadable installers are attached to
[GitHub Releases](https://github.com/idealiner/local-music-studio/releases).
The instructions below also apply when preparing a fork or a future release.

## Publish source

1. Open this folder in VS Code and review **Source Control**. `.gitignore` excludes
   `dist/`, recordings, models, state, runtimes, environments and generated files.
2. Run `python3 tools/check_public_source.py` before staging changes.
3. Create an empty GitHub repository called `local-music-studio` in your account.
4. Use VS Code's Source Control to stage the public source, commit it under your
   own configured Git identity, then add your repository URL and push `main`.

Equivalent commands, after reviewing the files:

```sh
git add .
git diff --cached --stat
git commit -m "Add Local Music Studio 0.3.3"
git remote add origin YOUR_GITHUB_REPOSITORY_URL
git push -u origin main
```

Replace the URL placeholder with your own repository's URL. The MIT license covers
the application; retain all third-party notices and engine-patch attribution.

## Publish the installer as release assets

The complete offline installer is about 3.7 GB. Keep it out of source control.
GitHub's [release documentation](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)
states that each release asset must be under 2 GiB. The included helper creates
1-GiB pieces, hashes for every piece, and a safe reassembly script:

```sh
python3 tools/prepare_release_assets.py \
  --installer dist/LocalMusicStudio-0.3.3-Linux-x86_64.run \
  --output dist/github-release-assets
```

This operation creates another installer-sized set of files. Run it only when
preparing a release, and use a different output path if disk space is limited.
The helper refuses an existing output folder rather than overwriting it.

Create a release for tag `v0.3.3` using your committed source, then attach every
file from `dist/github-release-assets/`, plus `dist/START-HERE.txt`,
`dist/VERIFICATION.json`, the source ZIP and its checksum. Do not upload `data/`,
`state/` or a private studio backup. The checksum detects corruption; it is not a
publisher signature. This workflow does not publish anything automatically.

## Colleagues downloading split assets

Download all `.part001`, `.part002`, … files together with `parts.json` and
`reassemble-installer.py` into the same folder. With Python 3.12:

```sh
python3 reassemble-installer.py
```

The helper checks every part and the reconstructed installer's SHA-256 before
publishing the executable. It never runs the installer automatically. Then follow
`START-HERE.txt`. For direct colleague-to-colleague transfer, the single complete
`.run` in `dist/` is simpler and needs no splitting.
