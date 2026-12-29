"""Native Windows GUI entry point with visible startup failures and offline checks."""
import os
from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
for name in ['state/cache', 'data/jobs', 'data/voices']:
    (ROOT / name).mkdir(parents=True, exist_ok=True)
os.environ['PATH'] = str(ROOT / 'runtime/tools') + os.pathsep + str(ROOT / 'runtime') + os.pathsep + os.environ.get('PATH', '')
os.environ.update({'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
                   'HF_HUB_DISABLE_TELEMETRY': '1', 'DO_NOT_TRACK': '1', 'RVC_CUDA_GRAPH': '0'})
try:
    from app import main
    raise SystemExit(main())
except SystemExit:
    raise
except Exception:
    message = traceback.format_exc()
    (ROOT / 'state').mkdir(exist_ok=True)
    (ROOT / 'state/launch-error.log').write_text(message, encoding='utf-8')
    import ctypes
    ctypes.windll.user32.MessageBoxW(None,
        'Local Music Studio could not start. Run Install.cmd to repair offline protection.\n\n'
        'Details were saved in state/launch-error.log.\n\n' + message[-1200:],
        'Local Music Studio', 0x10)
    raise SystemExit(1)
