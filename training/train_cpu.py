"""Single-process CPU adapter for the upstream RVC training loop.

Learning code and losses stay upstream. TensorBoard/image logging is replaced
with local JSON metrics; atomic inference exports are saved every ten batches.
"""
import os,sys,time,json,types,logging,importlib.util,hashlib
from pathlib import Path
if os.name=='nt':
 from lms_files import publish
else:
 def publish(temporary,destination):temporary.replace(destination)
ROOT=Path(os.environ['RVC_ROOT']);RUN=Path(os.environ['VOICE_RUN'])
sys.path.insert(0,str(ROOT/'rvc'))
import numpy as np
import torch
torch.set_num_threads(6);torch.set_num_interop_threads(1)
original_load=torch.load
def restricted_load(*args,**kwargs):
 kwargs['weights_only']=True
 return original_load(*args,**kwargs)
torch.load=restricted_load
class Writer:
 def __init__(self,*args,**kwargs):pass
 def add_scalar(self,tag,value,step):
  if tag not in ['loss/g/total','loss/d/total','loss/g/mel']:return
  value=float(value.detach() if hasattr(value,'detach') else value)
  if not np.isfinite(value):raise RuntimeError('Non-finite training loss')
  with (RUN/'metrics.jsonl').open('a') as f:f.write(json.dumps({'step':step,'tag':tag,'value':value})+'\n')
 def add_image(self,*args,**kwargs):pass
 def add_audio(self,*args,**kwargs):pass
 def add_histogram(self,*args,**kwargs):pass
stub=types.ModuleType('torch.utils.tensorboard');stub.SummaryWriter=Writer;sys.modules['torch.utils.tensorboard']=stub
logging.basicConfig(level=logging.INFO)
epochs=int(os.environ.get('VOICE_TRAIN_EPOCHS','5'))
assert 2<=epochs<=24
sys.argv=['train_cpu.py','-e','test','-sr','32k','-f0','1','-bs','1','-g','',
 '-te',str(epochs+1),'-se','1','-sw','0','-v','v2','-l','1','-c','0',
 '-pg',str(ROOT/'models/pretrained_v2/f0G32k.pth'),'-pd',str(ROOT/'models/pretrained_v2/f0D32k.pth')]
spec=importlib.util.spec_from_file_location('local_cpu_training',ROOT/'rvc/train/train.py')
engine=importlib.util.module_from_spec(spec);sys.modules[spec.name]=engine;spec.loader.exec_module(engine)
engine.utils.plot_spectrogram_to_numpy=lambda *_args,**_kwargs:np.zeros((1,1,3),dtype='uint8')
original_loader=engine.DataLoader
def single_process_loader(*args,**kwargs):
 kwargs.update(num_workers=0,persistent_workers=False,pin_memory=False)
 kwargs.pop('prefetch_factor',None)
 return original_loader(*args,**kwargs)
engine.DataLoader=single_process_loader
began=time.monotonic();deadline=min(began+float(os.environ.get('TRAIN_LIMIT_SECONDS','1100')),float(os.environ.get('TRAIN_DEADLINE_MONOTONIC','inf')))
control={'optimizer_updates':0,'batches':0,'epochs_completed':0};active={}
class BudgetReached(Exception):pass
def export():
 if not active.get('generator') or not control['batches']:return
 h=engine.hps;g=active['generator']
 config=[h.data.filter_length//2+1,32,h.model.inter_channels,h.model.hidden_channels,h.model.filter_channels,h.model.n_heads,h.model.n_layers,h.model.kernel_size,h.model.p_dropout,h.model.resblock,h.model.resblock_kernel_sizes,h.model.resblock_dilation_sizes,h.model.upsample_rates,h.model.upsample_initial_channel,h.model.upsample_kernel_sizes,h.model.spk_embed_dim,h.model.gin_channels,h.data.sampling_rate]
 weights={k:v.detach().cpu().half() for k,v in g.state_dict().items() if 'enc_q' not in k}
 checkpoint={'weight':weights,'config':config,'version':'v2','f0':1,'sr':'32k','info':f"CPU test pilot: {control['batches']} gradient-update batches; not a production-quality clone",'training_batches':control['batches']}
 target=RUN/'models/voice-test-v1.pth';part=target.with_suffix('.partial');torch.save(checkpoint,part);publish(part,target)
 with target.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
 info={'training_batches':control['batches'],'version':'v2','f0':1,'sample_rate':32000,'sha256':digest}
 sidecar=RUN/'models/model-info.json';temporary=sidecar.with_suffix('.tmp');temporary.write_text(json.dumps(info,indent=2));publish(temporary,sidecar)
 print('SAVED TEST MODEL',control['batches'],'batches',flush=True)
def progress():
 data={**control,'elapsed_seconds':time.monotonic()-began}
 part=RUN/'training-progress.tmp';part.write_text(json.dumps(data,indent=2));publish(part,RUN/'training-progress.json')
original_step=torch.optim.AdamW.step
def tracked_step(self,*args,**kwargs):
 if time.monotonic()>deadline:raise BudgetReached()
 value=original_step(self,*args,**kwargs);control['optimizer_updates']+=1
 if control['optimizer_updates']%2==0:
  control['batches']+=1;progress()
  if control['batches']%10==0:export()
 return value
torch.optim.AdamW.step=tracked_step
original_epoch=engine.train_and_evaluate
def tracked_epoch(*args,**kwargs):
 active['generator']=args[3][0]
 original_epoch(*args,**kwargs)
 control['epochs_completed']=args[1];export();progress()
engine.train_and_evaluate=tracked_epoch
status='complete'
try:
 engine.run(0,1,engine.hps,engine.utils.get_logger(engine.hps.model_dir),False)
except BudgetReached:
 status='training_budget_reached';print('Training time budget reached; keeping the latest test model',flush=True)
finally:
 export();progress()
 (RUN/'training-run.json').write_text(json.dumps({**control,'status':status,'elapsed_seconds':time.monotonic()-began,'single_process_cpu':True,'restricted_weights_loader':True},indent=2))
