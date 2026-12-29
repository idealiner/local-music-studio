"""Machine-specific paths live in ignored state/paths.json, never in source."""
import json,os,sys
from pathlib import Path
APP=Path(__file__).resolve().parent
try:PATHS=json.loads((APP/'state/paths.json').read_text())
except (OSError,ValueError):PATHS={}
def path(name,default):
 value=Path(os.environ.get('LMS_'+name.upper(),PATHS.get(name,str(default)))).expanduser()
 # A venv's Python is often a symlink; dereferencing it loses pyvenv.cfg discovery.
 return Path(os.path.abspath(value)) if name=='qt_python' else value.resolve()
ACE_ROOT=path('ace_root',APP/'engines/ace-step')
RVC_ROOT=path('rvc_root',APP/'engines/rvc')
CPU_ENV=path('cpu_env',APP/'.voice-venv')
QT_PYTHON=path('qt_python',APP/'.venv/bin/python' if (APP/'.venv/bin/python').exists() else sys.executable)
DEMUCS_REPO=path('demucs_repo',APP/'engines/demucs-models')
if __name__=='__main__':
 print({'qt_python':QT_PYTHON,'ace_root':ACE_ROOT,'rvc_root':RVC_ROOT,'cpu_env':CPU_ENV,'demucs_repo':DEMUCS_REPO}[sys.argv[1]])

# The offline installer exposes its runtime here inside the network-isolated app.
BUNDLE_PREFIX=Path('/opt/local-music-studio-runtime')
BUNDLED=(APP/'runtime/tools').is_dir()
BUNDLE_LIBS=str(BUNDLE_PREFIX/'lib') if BUNDLED else ''
ENGINE_PATH=str(BUNDLE_PREFIX/'tools')+':/usr/bin:/bin' if BUNDLED else '/usr/bin:/bin'
def tool(name):
 bundled=APP/'runtime/tools'/name
 return str(bundled) if bundled.is_file() else '/usr/bin/'+name
def engine_tool(name):
 return str(BUNDLE_PREFIX/'tools'/name) if BUNDLED else '/usr/bin/'+name
