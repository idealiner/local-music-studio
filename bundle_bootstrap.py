"""Relocate the offline bundle without carrying any previous user's settings."""
import json
import os
from pathlib import Path
import sys
APP=Path(__file__).resolve().parent
os.umask(0o077)
for name in ['state','data/jobs','data/voices']:
    (APP/name).mkdir(parents=True,exist_ok=True)
paths={'ace_root':str(APP/'engines/ace-step'),'qt_python':str(APP/'runtime/env/bin/python'),
       'rvc_root':str(APP/'engines/rvc'),'cpu_env':str(APP/'runtime/env'),
       'demucs_repo':str(APP/'engines/demucs-models')}
(APP/'state/paths.json').write_text(json.dumps(paths,indent=2))
os.execv(str(APP/'runtime/env/bin/python'),[str(APP/'runtime/env/bin/python'),str(APP/'app.py'),*sys.argv[1:]])
