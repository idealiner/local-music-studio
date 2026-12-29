#!/usr/bin/python3
"""Offline, per-user installer. No root privileges, downloads or package manager."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid

MARKER=b'__LOCAL_MUSIC_STUDIO_PAYLOAD__\n'
VERSION='0.3.3'

def locate_payload(stream):
    for line in iter(stream.readline,b''):
        if line==MARKER:return
    raise ValueError('Installer payload not found.')

def safe_extract(stream,stage):
    with tarfile.open(fileobj=stream,mode='r|gz') as archive:
        for member in archive:
            target=stage/member.name
            if member.name.startswith('/') or '..' in Path(member.name).parts:
                raise ValueError('Unsafe archive path.')
            if not (member.isfile() or member.isdir() or member.issym()):
                raise ValueError('Unsupported archive entry.')
            if member.issym():
                link=member.linkname
                if link.startswith('/'):
                    if not link.startswith('/opt/local-music-studio-runtime/'):raise ValueError('Unsafe absolute link.')
                elif not (target.parent/link).resolve().is_relative_to(stage.resolve()):
                    raise ValueError('Unsafe relative link.')
            archive.extract(member,stage,filter='data' if not member.issym() else 'fully_trusted')

def verify(payload):
    manifest=json.loads((payload/'BUNDLE_MANIFEST.json').read_text())
    for row in manifest['files']:
        file=payload/row['path']
        if row.get('link'):
            if not file.is_symlink() or os.readlink(file)!=row['link']:raise ValueError('Link integrity check failed.')
        else:
            with file.open('rb') as source:digest=hashlib.file_digest(source,'sha256').hexdigest()
            if digest!=row['sha256']:raise ValueError('File integrity check failed: '+row['path'])
    expected={row['path'] for row in manifest['files']}|{'BUNDLE_MANIFEST.json'}
    actual={p.relative_to(payload).as_posix() for p in payload.rglob('*') if p.is_file() or p.is_symlink()}
    if actual!=expected:raise ValueError('Unexpected or missing bundle files.')
    return manifest

def install(archive,destination,home,desktop=True,replace=False):
    if platform.machine()!='x86_64':raise ValueError('This installer is for Intel/AMD 64-bit Linux PCs.')
    if tuple(map(int,platform.libc_ver()[1].split('.')[:2]))<(2,39):
        raise ValueError('Requires Linux Mint 22 / Ubuntu 24.04 or another glibc 2.39+ system.')
    destination=destination.expanduser().absolute()
    if destination.exists():raise ValueError('Destination already exists. Choose a new folder; existing recordings are never replaced.')
    destination.parent.mkdir(parents=True,exist_ok=True)
    needed=6*1024**3
    if shutil.disk_usage(destination.parent).free<needed:raise ValueError('At least 6 GB free is required for installation.')
    stage=Path(tempfile.mkdtemp(prefix='.music-studio-install-',dir=destination.parent))
    try:
        with archive.open('rb') as stream:
            locate_payload(stream);safe_extract(stream,stage)
        payload=stage/'payload';manifest=verify(payload)
        payload.rename(destination);destination.chmod(0o700)
        if desktop:
            menu=home/'.local/share/applications/local-music-studio-bundle.desktop'
            menu.parent.mkdir(parents=True,exist_ok=True)
            # Escape desktop-entry argument expansion, quotes and shell metacharacters.
            def quote(value):return '"'+str(value).replace('\\','\\\\').replace('"','\\"').replace('`','\\`').replace('$','\\$').replace('%','%%')+'"'
            entry='\n'.join(['[Desktop Entry]','Type=Application','Name=Local Music Studio (Offline)',
                'Comment=Offline vocals and music covers','Exec=/bin/sh '+quote(destination/'launch.sh'),
                'Icon='+str(destination/'icon.svg'),'Terminal=false','Categories=AudioVideo;Audio;Music;',
                'StartupNotify=true',''])
            menu.write_text(entry);menu.chmod(0o644)
        return manifest
    finally:shutil.rmtree(stage)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('archive',type=Path)
    parser.add_argument('--destination',type=Path);parser.add_argument('--home',type=Path,default=Path.home())
    parser.add_argument('--no-desktop',action='store_true');parser.add_argument('--yes',action='store_true')
    args=parser.parse_args();os.umask(0o077)
    target=args.destination or args.home/'.local/share/local-music-studio'/('app-'+VERSION)
    if not shutil.which('zenity'):args.yes=True
    if not args.yes:
        result=subprocess.run(['zenity','--question','--title=Install Local Music Studio',
            '--text=Install Local Music Studio for this user?\n\nIncludes offline engines and public base models. No internet or administrator password is needed.\n\nLocation: '+str(target)],check=False)
        if result.returncode:return 0
    progress=None
    try:
        if not args.yes:progress=subprocess.Popen(['zenity','--progress','--pulsate','--no-cancel','--auto-close',
            '--title=Installing Local Music Studio','--text=Extracting and verifying the offline bundle…'],stdin=subprocess.PIPE)
        install(args.archive,target,args.home,not args.no_desktop)
    except Exception as error:
        if args.yes:print(str(error),file=sys.stderr)
        else:subprocess.run(['zenity','--error','--title=Installation stopped','--text='+str(error)])
        return 1
    finally:
        if progress:progress.stdin.close();progress.wait()
    if not args.yes:subprocess.run(['zenity','--info','--title=Local Music Studio installed',
        '--text=Installation complete. Open Local Music Studio (Offline) from your applications menu.\n\nAll processing stays offline. You can delete the installer after sharing it.'])
    print(target);return 0
if __name__=='__main__':raise SystemExit(main())
