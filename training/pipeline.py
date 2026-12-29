import os,sys,time,json,socket,subprocess,hashlib,shutil
from pathlib import Path
ROOT=Path(os.environ['RVC_ROOT']);RUN=Path(os.environ['VOICE_RUN']);CODE=Path(__file__).resolve().parent
if os.name=='nt':
 from windows_security import offline_check
 protection=offline_check();interfaces=protection['interfaces'];outbound=protection['outbound_connect_errno']
else:
 interfaces=socket.if_nameindex()
 with socket.socket() as s:
  s.settimeout(1);outbound=s.connect_ex(('1.1.1.1',443))
 assert all(name=='lo' for _,name in interfaces) and outbound==101
from budget import training_budget
budget=training_budget(int(os.environ.get('VOICE_TRAIN_MINUTES','25')))
started=time.monotonic();deadline=started+min(budget['limit_seconds']-4,float(os.environ.get('VOICE_PROCESSING_SECONDS','1490')))
report={'status':'running','started_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'network_interfaces':interfaces,'outbound_connect_errno':outbound,'hard_processing_limit_seconds':budget['limit_seconds'],'training_epoch_target':budget['epochs']}
for part in ['logs/test','assets/weights']:(RUN/'work'/part).mkdir(parents=True,exist_ok=True)
for part in ['i18n','configs']:
 link=RUN/'work'/part
 if not link.exists():
  if os.name=='nt':shutil.copytree(ROOT/'rvc'/part,link)
  else:link.symlink_to(ROOT/'rvc'/part,target_is_directory=True)
def save():
 (RUN/'run-report.json').write_text(json.dumps(report,indent=2))
save()
try:
 stages=[('prepare.py','preparing_dataset'),('train_cpu.py','training')]
 if os.environ.get('VOICE_TEST_INPUT'):stages.append(('infer_model.py','testing_voice'))
 for script,stage in stages:
  report['stage']=stage;save();print('STAGE',stage,flush=True)
  environment=os.environ.copy()
  environment['VOICE_TRAIN_EPOCHS']=str(budget['epochs'])
  if script=='train_cpu.py':
   reserve=110 if os.environ.get('VOICE_TEST_INPUT') else 15
   environment['TRAIN_LIMIT_SECONDS']=str(max(1,deadline-time.monotonic()-reserve))
   environment['TRAIN_DEADLINE_MONOTONIC']=str(deadline-reserve)
  t=time.monotonic()
  with (RUN/(stage+'.log')).open('w') as log:
   subprocess.run([os.environ.get('LMS_ENGINE_PYTHON',str(ROOT/'venv/bin/python')),*(['-X','utf8'] if os.name=='nt' else []),'-u',str(CODE/script)],cwd=RUN/'work',env=environment,stdout=log,stderr=subprocess.STDOUT,timeout=max(1,deadline-time.monotonic()),check=True)
  report[stage+'_seconds']=time.monotonic()-t;save()
 report['status']='complete'
except Exception as error:
 report.update(status='stopped',error=str(error))
finally:
 report['elapsed_seconds']=time.monotonic()-started
 report['test_model_exists']=(RUN/'models/voice-test-v1.pth').exists()
 if report['test_model_exists']:
  report['model_sha256']=hashlib.file_digest((RUN/'models/voice-test-v1.pth').open('rb'),'sha256').hexdigest()
 save();print('FINAL',json.dumps(report),flush=True)
raise SystemExit(0 if report['status']=='complete' else 1)
