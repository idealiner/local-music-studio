"""Build an offline Linux x86-64 installer from allowlisted software and public models.

Never walks app data/, state/, results/, user model folders, or media folders.
Installed dependency code is bundled without caches, bytecode, media or local metadata.
"""
import argparse
import base64
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import time

APP=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(APP))
from build_source import source_files
from config import ACE_ROOT,RVC_ROOT,CPU_ENV,QT_PYTHON,DEMUCS_REPO
PREFIX='/opt/local-music-studio-runtime'
BAD_DIRS={'.git','__pycache__','.cache','tests','test','node_modules'}
BAD_EXT={'.pyc','.pyo','.wav','.mp3','.flac','.m4a','.ogg','.mp4','.pth','.index','.npz','.npy'}
MODEL_FILES={
 'engines/ace-step/models/Qwen3-Embedding-0.6B-Q8_0.gguf':ACE_ROOT/'models/Qwen3-Embedding-0.6B-Q8_0.gguf',
 'engines/ace-step/models/acestep-v15-turbo-Q4_K_M.gguf':ACE_ROOT/'models/acestep-v15-turbo-Q4_K_M.gguf',
 'engines/ace-step/models/vae-BF16.gguf':ACE_ROOT/'models/vae-BF16.gguf',
 'engines/rvc/models/rmvpe.pt':RVC_ROOT/'models/rmvpe.pt',
 'engines/rvc/models/pretrained_v2/f0G32k.pth':RVC_ROOT/'models/pretrained_v2/f0G32k.pth',
 'engines/rvc/models/pretrained_v2/f0D32k.pth':RVC_ROOT/'models/pretrained_v2/f0D32k.pth',
 'engines/rvc/rvc/assets/hubert_base/config.json':RVC_ROOT/'rvc/assets/hubert_base/config.json',
 'engines/rvc/rvc/assets/hubert_base/preprocessor_config.json':RVC_ROOT/'rvc/assets/hubert_base/preprocessor_config.json',
 'engines/rvc/rvc/assets/hubert_base/pytorch_model.bin':RVC_ROOT/'rvc/assets/hubert_base/pytorch_model.bin',
 'engines/demucs-models/955717e8-8726e21a.th':DEMUCS_REPO/'955717e8-8726e21a.th'}

def digest(file):
 with file.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def copy_file(source,target,executable=False):
 target.parent.mkdir(parents=True,exist_ok=True)
 with source.open('rb') as src,target.open('wb') as out:shutil.copyfileobj(src,out,1024*1024)
 target.chmod(0o755 if executable or source.stat().st_mode&0o111 else 0o644)

def copy_tree(source,target):
 for p in sorted(source.rglob('*')):
  rel=p.relative_to(source)
  if BAD_DIRS.intersection(rel.parts) or p.suffix.lower() in BAD_EXT or p.name in {'direct_url.json','RECORD'}:continue
  if p.is_file():copy_file(p,target/rel)

def build(stage,output,checkpoint_engine=None):
 if stage.exists():raise ValueError('Use a new build-stage directory.')
 stage.mkdir(parents=True);payload=stage/'payload';payload.mkdir()
 print('Copying public app source',flush=True)
 for p in source_files():copy_file(p,payload/p.relative_to(APP))
 copy_file(APP/'bundle_bootstrap.py',payload/'bundle_bootstrap.py')
 print('Copying public engine code and base models',flush=True)
 for p in ACE_ROOT.joinpath('native').iterdir():
  if p.is_file() and (p.name=='ace-synth' or '.so' in p.name):copy_file(p,payload/'engines/ace-step/native'/p.name)
 checkpoint_engine=checkpoint_engine or ACE_ROOT/'native/checkpoint-engine'
 if not (checkpoint_engine/'ace-synth').is_file():raise ValueError('Build the checkpoint engine first; see engine/README.md')
 for file in checkpoint_engine.iterdir():
  if file.is_file() and (file.name=='ace-synth' or '.so' in file.name):
   copy_file(file,payload/'engines/ace-step/native/checkpoint-engine'/file.name)
 for folder in ['infer','train','configs','tools','i18n']:
  copy_tree(RVC_ROOT/'rvc'/folder,payload/'engines/rvc/rvc'/folder)
 copy_file(RVC_ROOT/'rvc/LICENSE',payload/'LICENSES/RVC-MIT.txt')
 copy_file(ACE_ROOT/'source/LICENSE',payload/'LICENSES/ACE-Step-source.txt')
 from training.run_test import BASE_HASHES
 for rel,p in MODEL_FILES.items():
  if p.name in BASE_HASHES and digest(p)!=BASE_HASHES[p.name]:raise ValueError('Unverified training base checkpoint')
  if p.suffix=='.gguf':
   metadata=json.loads((ACE_ROOT/'model-metadata.json').read_text())
   expected=next(x['lfs']['sha256'] for x in metadata['siblings'] if x['rfilename']==p.name)
   if digest(p)!=expected:raise ValueError('Unverified ACE model')
  if p.name=='955717e8-8726e21a.th' and digest(p)!='8726e21a993978c7ba086d3872e7608d7d5bfca646ca4aca459ffda844faa8b4':raise ValueError('Unverified Demucs model')
  copy_file(p,payload/rel)
 print('Bundling relocatable CPU dependencies',flush=True)
 site=payload/'runtime/env/lib/python3.12/site-packages'
 for base in [CPU_ENV,RVC_ROOT/'venv']:
  src=base/'lib/python3.12/site-packages'
  for info in src.glob('*.dist-info'):
   name=re.split(r'-\d',info.name)[0]
   if site.exists():
    for old in site.glob(name+'-*.dist-info'):shutil.rmtree(old)
  copy_tree(src,site)
 python=payload/'runtime/python'
 copy_file(Path('/usr/bin/python3.12'),python/'bin/python3.12',True)
 copy_tree(Path('/usr/lib/python3.12'),python/'lib/python3.12')
 # The namespace alias makes the base interpreter and venv relocatable.
 env=payload/'runtime/env';(env/'bin').mkdir(parents=True)
 (env/'bin/python').symlink_to(PREFIX+'/python/bin/python3.12')
 (env/'pyvenv.cfg').write_text('home = '+PREFIX+'/python/bin\ninclude-system-site-packages = false\nversion = 3.12.3\n')
 (payload/'engines/rvc/venv').symlink_to('../../runtime/env')
 print('Bundling audio tools and native library dependencies',flush=True)
 native=[]
 for name in ['ffmpeg','ffprobe','ffplay','bwrap','prlimit','timeout','zenity']:
  src=Path(shutil.which(name));copy_file(src,payload/'runtime/tools'/name,True);native.append(src)
 native += [Path('/usr/bin/python3.12')]
 native += [p for p in checkpoint_engine.iterdir() if p.is_file() and (p.name=='ace-synth' or '.so' in p.name)]
 for rel in ['PySide6/QtCore.abi3.so','PySide6/QtGui.abi3.so','PySide6/QtWidgets.abi3.so',
             'PySide6/Qt/plugins/platforms/libqxcb.so','PySide6/Qt/plugins/platforms/libqoffscreen.so']:
  native.append(CPU_ENV/'lib/python3.12/site-packages'/rel)
 source_libs=APP/'runtime/usr/lib/x86_64-linux-gnu'
 env_vars={**os.environ,'LD_LIBRARY_PATH':str(checkpoint_engine)+':'+str(source_libs)+':'+str(CPU_ENV/'lib/python3.12/site-packages/PySide6/Qt/lib')}
 libraries={}
 for file in native:
  text=subprocess.check_output(['ldd',str(file)],text=True,env=env_vars)
  if 'not found' in text:raise ValueError('A native runtime dependency is missing: '+str(file))
  for line in text.splitlines():
   match=re.search(r'=> (/[^ ]+)',line)
   if match:
    lib=Path(match[1])
    if not lib.name.startswith('libggml') and lib.name not in {'libc.so.6','libm.so.6','libpthread.so.0','libdl.so.2','librt.so.1'}:libraries[lib.name]=lib
 for name,lib in libraries.items():copy_file(lib,payload/'runtime/lib'/name)
 print('Collecting dependency licenses and source pointers',flush=True)
 notices=[];packages=set()
 for file in [*libraries.values(),*native]:
  result=subprocess.run(['dpkg-query','-S',str(file.resolve())],capture_output=True,text=True)
  if result.returncode:continue
  pkg=result.stdout.split(': ',1)[0]
  if pkg in packages:continue
  packages.add(pkg);simple=pkg.split(':')[0]
  copyright=Path('/usr/share/doc')/simple/'copyright'
  if copyright.exists():copy_file(copyright,payload/'LICENSES/system'/(simple+'-copyright.txt'))
  meta=subprocess.run(['dpkg-query','-W','-f','${source:Package}\t${source:Version}',pkg],capture_output=True,text=True)
  if meta.returncode==0:
   source,version=meta.stdout.split('\t');notices.append({'package':pkg,'source':source,'version':version,'source_url':f'https://launchpad.net/ubuntu/+source/{source}/{version}'})
 for p in Path('/usr/share/common-licenses').iterdir():
  if p.is_file():copy_file(p,payload/'LICENSES/common'/p.name)
 (payload/'LICENSES/SYSTEM-SOURCES.json').write_text(json.dumps(notices,indent=2))
 model_sources=[{'path':rel,'sha256':digest(p),'source':(
  'https://huggingface.co/Serveurperso/ACE-Step-1.5-GGUF' if p.suffix=='.gguf' else
  'https://huggingface.co/facebook/hubert-base-ls960' if 'hubert_base' in rel else
  'https://github.com/facebookresearch/demucs' if p.suffix=='.th' else
  'https://huggingface.co/lj1995/VoiceConversionWebUI')}
  for rel,p in MODEL_FILES.items()]
 (payload/'LICENSES/PUBLIC-MODELS.json').write_text(json.dumps(model_sources,indent=2))
 (payload/'LICENSES/BUNDLE-NOTICES.txt').write_text('''Local Music Studio app: MIT. Third-party components retain their original licenses.
Public ACE-Step GGUF models: MIT (Serveurperso/ACE-Step-1.5-GGUF).
RVC source and base checkpoints / RMVPE: MIT (RVC-Project and lj1995/VoiceConversionWebUI).
HuBERT base feature encoder: Apache-2.0 (facebook/hubert-base-ls960).
Demucs source and base separator: MIT (facebookresearch/demucs).
Python: PSF license, see runtime/python/lib/python3.12/LICENSE.txt.
Python dependency license texts are retained in runtime/env/lib/python3.12/site-packages/*.dist-info/.
Qt/PySide6 are dynamically linked and replaceable: LGPLv3/GPLv3/commercial terms as specified by each module.
Qt 6.8.3 corresponding source: https://download.qt.io/archive/qt/6.8/6.8.3/single/
PySide6 6.8.3 corresponding source: https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.8.3-src/
FFmpeg and other native binaries: see system/ copyright notices, common/ license texts, and SYSTEM-SOURCES.json.
No model trained on the app owner's voice or recordings is included.
''')
 finish_bundle(payload,output)

def finish_bundle(payload,output):
 print('Auditing privacy and writing integrity manifest',flush=True)
 rows=[];private=(os.environ.get('USER','').encode(),str(Path.home()).encode())
 for p in sorted(payload.rglob('*')):
  rel=p.relative_to(payload).as_posix()
  if rel=='BUNDLE_MANIFEST.json':continue
  if rel.split('/')[0] in {'data','state','results'}:raise ValueError('Private runtime data in bundle: '+rel)
  if p.is_symlink():rows.append({'path':rel,'link':os.readlink(p)});continue
  if not p.is_file():continue
  if p.suffix.lower() in {'.wav','.mp3','.m4a','.flac','.ogg','.opus','.wma','.mp4','.index','.npz','.npy'}:raise ValueError('Unexpected media/model file: '+rel)
  if p.suffix.lower() in {'.pth','.pt','.th','.bin','.gguf'} and not rel.startswith('runtime/') and rel not in MODEL_FILES:raise ValueError('Unallowlisted model: '+rel)
  if p.stat().st_size<4*1024*1024:
   data=p.read_bytes()
   if any(value and len(value)>6 and value in data for value in private):raise ValueError('Personal identifier in '+rel)
  rows.append({'path':rel,'sha256':digest(p),'bytes':p.stat().st_size})
 manifest={'version':'0.3.3','target':'Linux x86-64, glibc 2.39+, Mint 22 / Ubuntu 24.04',
           'private_recordings_included':False,'personal_voice_models_included':False,
           'network_required':False,'cpu_only':True,
           'features':['vocals','music-cover','voice-training-budget','smooth-pitch-slips','voice-artifact-reduction','final-voice-cleanup','gentle-strong-cleanup','saved-conversion-cleanup','separate-post-conversion-cleanup','before-after-cleanup-comparison','polish-original','production-presets','tempo-key','another-take','checkpoint-resume','saved-step-audio','optional-render-time-limit'],
           'unpacked_bytes':sum(r.get('bytes',0) for r in rows),'files':rows}
 (payload/'BUNDLE_MANIFEST.json').write_text(json.dumps(manifest,indent=2))
 installer=base64.b64encode((APP/'packaging/install.py').read_bytes()).decode()
 header='''#!/bin/sh
# Local Music Studio offline installer - Linux Mint 22 / Ubuntu 24.04 x86-64
set -eu
SCRIPT_TEMP=$(mktemp)
trap 'rm -f "$SCRIPT_TEMP"' EXIT HUP INT TERM
'''+"printf '%s' '"+installer+"' | base64 -d > \"$SCRIPT_TEMP\"\n"+'''python3 "$SCRIPT_TEMP" "$0" "$@"
exit
__LOCAL_MUSIC_STUDIO_PAYLOAD__
'''
 output.parent.mkdir(parents=True,exist_ok=True)
 print('Compressing installer (several GB)',flush=True)
 temporary_output=output.with_name('.'+output.name+'.building')
 with temporary_output.open('wb') as out:
  out.write(header.encode())
  with gzip.GzipFile(fileobj=out,mode='wb',compresslevel=1,mtime=0) as gz:
   with tarfile.open(fileobj=gz,mode='w|',dereference=False) as archive:
    def clean(info):info.uid=info.gid=0;info.uname=info.gname='';info.mtime=0;info.pax_headers={};return info
    archive.add(payload,arcname='payload',filter=clean)
 temporary_output.chmod(0o755)
 temporary_output.replace(output)
 report={'version':'0.3.3','installer':output.name,'bytes':output.stat().st_size,'sha256':digest(output),'unpacked_bytes':manifest['unpacked_bytes'],'files':len(rows),'privacy_audit':'passed'}
 output.with_suffix('.build.json').write_text(json.dumps(report,indent=2))
 output.with_suffix('.sha256').write_text(report['sha256']+'  '+output.name+'\n')
 print(json.dumps(report),flush=True)
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--stage',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
 parser.add_argument('--checkpoint-engine',type=Path)
 args=parser.parse_args();build(args.stage,args.output,args.checkpoint_engine)
