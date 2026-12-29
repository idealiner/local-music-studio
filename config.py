"""Machine-specific paths live in ignored state/paths.json, never in source."""
import json,os,sys,shutil
from pathlib import Path
APP=Path(__file__).resolve().parent
IS_WINDOWS=os.name=='nt'
try:PATHS=json.loads((APP/'state/paths.json').read_text())
except (OSError,ValueError):PATHS={}
def path(name,default):
 value=Path(os.environ.get('LMS_'+name.upper(),PATHS.get(name,str(default)))).expanduser()
 # A venv's Python is often a symlink; dereferencing it loses pyvenv.cfg discovery.
 return Path(os.path.abspath(value)) if name=='qt_python' else value.resolve()
ACE_ROOT=path('ace_root',APP/'engines/ace-step')
RVC_ROOT=path('rvc_root',APP/'engines/rvc')
CPU_ENV=path('cpu_env',APP/'runtime' if IS_WINDOWS else APP/'.voice-venv')
QT_PYTHON=path('qt_python',APP/'runtime/pythonw.exe' if IS_WINDOWS else (APP/'.venv/bin/python' if (APP/'.venv/bin/python').exists() else sys.executable))
DEMUCS_REPO=path('demucs_repo',APP/'engines/demucs-models')
if __name__=='__main__':
 print({'qt_python':QT_PYTHON,'ace_root':ACE_ROOT,'rvc_root':RVC_ROOT,'cpu_env':CPU_ENV,'demucs_repo':DEMUCS_REPO}[sys.argv[1]])

# The offline installer exposes its runtime here inside the network-isolated app.
BUNDLE_PREFIX=Path('/opt/local-music-studio-runtime')
BUNDLED=not IS_WINDOWS and (APP/'runtime/tools').is_dir()
BUNDLE_LIBS=str(BUNDLE_PREFIX/'lib') if BUNDLED else ''
ENGINE_PATH=str(BUNDLE_PREFIX/'tools')+':/usr/bin:/bin' if BUNDLED else '/usr/bin:/bin'
def tool(name):
 if IS_WINDOWS:
  candidate=APP/'runtime/tools'/(name+'.exe')
  return str(candidate) if candidate.is_file() else (shutil.which(name) or name+'.exe')
 bundled=APP/'runtime/tools'/name
 return str(bundled) if bundled.is_file() else '/usr/bin/'+name
def engine_tool(name):
 if IS_WINDOWS:return tool(name)
 return str(BUNDLE_PREFIX/'tools'/name) if BUNDLED else '/usr/bin/'+name

def worker_python():
 return str(CPU_ENV/'python.exe') if IS_WINDOWS else sys.executable

def rvc_python():
 return CPU_ENV/'python.exe' if IS_WINDOWS else RVC_ROOT/'venv/bin/python'

def script_arguments(script,*args):
 return (['-X','utf8'] if IS_WINDOWS else [])+[str(script),*map(str,args)]
