"""Configure existing local engines. Does not download or install models."""
import argparse,json,os,shutil,subprocess
from pathlib import Path
APP=Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--ace-root',type=Path,required=True,help='Folder containing native/ace-synth and models/')
parser.add_argument('--qt-python',type=Path,required=True,help='Python interpreter with PySide6 installed')
parser.add_argument('--rvc-root',type=Path,help='Optional RVC installation containing rvc/, venv/ and models/rmvpe.pt')
parser.add_argument('--cpu-env',type=Path,help='Optional shared CPU Python environment used by the voice runtime')
parser.add_argument('--demucs-repo',type=Path,help='Optional local Demucs model folder')
parser.add_argument('--desktop',action='store_true',help='Create a user application-menu entry and desktop shortcut')
args=parser.parse_args()
paths={key:str(Path(os.path.abspath(value.expanduser())) if key=='qt_python' else value.expanduser().resolve()) for key,value in vars(args).items() if key!='desktop' and value is not None}
if not Path(paths['ace_root'],'native/ace-synth').is_file():parser.error('ACE-Step executable not found')
if not Path(paths['qt_python']).is_file():parser.error('Qt Python interpreter not found')
os.umask(0o077)
for name in ['data','state']:
 folder=APP/name;folder.mkdir(exist_ok=True);folder.chmod(0o700)
(APP/'state/paths.json').write_text(json.dumps(paths,indent=2))
(APP/'launch.sh').chmod(0o755)
if args.desktop:
 entry='\n'.join(['[Desktop Entry]','Type=Application','Name=Local Music Studio',
   'Comment=Offline demo production and local singing voices',
   'Exec=/bin/sh "'+str(APP/'launch.sh').replace('"','\\"')+'"',
   'Icon='+str(APP/'icon.svg'),'Terminal=false','Categories=AudioVideo;Audio;Music;',
   'Keywords=ACE-Step;RVC;music;singing;offline;','StartupNotify=true',''])
 menu=Path.home()/'.local/share/applications/local-music-studio.desktop';menu.parent.mkdir(parents=True,exist_ok=True)
 menu.write_text(entry);menu.chmod(0o644)
 if shutil.which('update-desktop-database'):subprocess.run(['update-desktop-database',str(menu.parent)],check=True)
 desktop=Path(subprocess.check_output(['xdg-user-dir','DESKTOP'],text=True).strip()) if shutil.which('xdg-user-dir') else Path.home()/'Desktop'
 if desktop.is_dir():
  shortcut=desktop/'Local Music Studio.desktop';shortcut.write_text(entry);shortcut.chmod(0o755)
  if shutil.which('gio'):subprocess.run(['gio','set','-t','string',str(shortcut),'metadata::trusted','true'],check=False)
print('Local engine paths saved privately. Start with ./launch.sh. No downloads were performed.')
