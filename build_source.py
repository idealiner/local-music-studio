"""Allowlisted public source ZIP builder; never archive runtime/private folders."""
import argparse,hashlib,json,re,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
ROOT_FILES=['restoration.py','test_restoration.py','cleanup_reuse.py','cleanup_engine.py','final_cleanup.py','test_final_cleanup.py','artifact_reduction.py','test_artifact_reduction.py','checkpoints.py','test_checkpoints.py','render_recovery.py','polish.py','test_polish.py','music_controls.py','bundle_bootstrap.py','pitch_smoothing.py','test_pitch_smoothing.py','app.py','worker.py','voice_engine.py','training_dialog.py','config.py','configure.py','launch.sh',
 'icon.svg','up.svg','down.svg','requirements-gui.txt','README.md','SECURITY.md','THIRD_PARTY.md',
 'LICENSE','.gitignore','test_worker.py','test_training.py','test_training_dialog.py','test_app.py','build_source.py',
 'START-HERE.md','CONTRIBUTING.md','CHANGELOG.md','VERSION','requirements-dev.txt','local-music-studio.code-workspace','windows_security.py','windows_process.py','windows_engine.py','windows_launch.py','test_windows.py','requirements-windows.txt','Install.cmd','Launch.cmd','.gitattributes','lms_files.py']
FOLDERS={'training':{'.py','.md'},'LICENSES':{'.txt'},'packaging':{'.py','.md','.txt','.ps1','.cmd'},'engine':{'.patch','.md','.py','.txt','.h','.manifest'},
 'docs':{'.md'},'tools':{'.py'},'.vscode':{'.json'},'.github':{'.yml','.md'}}
def source_files():
 files=[ROOT/name for name in ROOT_FILES]
 for folder,extensions in FOLDERS.items():
  files.extend(p for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix in extensions)
 return sorted(files)
def build(output):
 records=[];payload=[]
 for path in source_files():
  relative=path.relative_to(ROOT).as_posix();data=path.read_bytes();text=data.decode('utf-8')
  if re.search('/'+'home'+r'/[^/\s]+/',text) or re.search(r'(?i)(?:sk-[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,})',text):
   raise ValueError(f'Personal path or credential-like content in {relative}')
  if path.is_symlink():raise ValueError(f'Symlink not allowed: {relative}')
  records.append({'file':relative,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)})
  payload.append((relative,data))
 output=output.expanduser().resolve();output.parent.mkdir(parents=True,exist_ok=True)
 with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as archive:
  for relative,data in payload:archive.writestr('local-music-studio/'+relative,data)
  archive.writestr('local-music-studio/SOURCE_MANIFEST.json',json.dumps({'source_only':True,'files':records},indent=2))
 print(json.dumps({'source_zip':str(output),'files':len(records),'bytes':output.stat().st_size,
  'sha256':hashlib.file_digest(output.open('rb'),'sha256').hexdigest(),'private_data_included':False},indent=2))
if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
 build(parser.parse_args().output)
