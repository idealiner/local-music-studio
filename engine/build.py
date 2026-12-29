"""Build the pinned, patched CPU engine from an already local source checkout."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from config import ACE_ROOT


def run(*args,**kwargs):
    return subprocess.run(args,check=True,**kwargs)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--build',type=Path,required=True)
    args=parser.parse_args();source=args.source.resolve();build=args.build.resolve()
    for path,revision in [(source,'47c0b50dd77b32a3dfc481586a7df8c20e6735aa'),(source/'ggml','4d74a9a872510faeeb62eaf44e00b373160b3e57')]:
        actual=subprocess.check_output(['git','-C',str(path),'rev-parse','HEAD'],text=True).strip()
        if actual!=revision:raise SystemExit('Source revision does not match the tested engine.')
    patch=Path(__file__).with_name('checkpoint-engine.patch')
    reverse=subprocess.run(['git','-C',str(source),'apply','--reverse','--check',str(patch)],capture_output=True)
    if reverse.returncode:
        run('git','-C',str(source),'apply','--check',str(patch))
        run('git','-C',str(source),'apply',str(patch))
    run('cmake','-S',str(source),'-B',str(build),'-DCMAKE_BUILD_TYPE=Release','-DCMAKE_BUILD_RPATH_USE_ORIGIN=ON',
        '-DCMAKE_C_FLAGS=-ffile-prefix-map='+str(source)+'=. -ffile-prefix-map='+str(build)+'=build',
        '-DCMAKE_CXX_FLAGS=-ffile-prefix-map='+str(source)+'=. -ffile-prefix-map='+str(build)+'=build',
        '-DGGML_CUDA=OFF','-DGGML_VULKAN=OFF','-DGGML_NATIVE=OFF','-DGGML_BACKEND_DL=ON','-DGGML_CPU_ALL_VARIANTS=ON')
    run('cmake','--build',str(build),'--target','ace-synth','-j','4')
    destination=ACE_ROOT/'native/checkpoint-engine';destination.mkdir(parents=True,exist_ok=True)
    for path in build.iterdir():
        if path.name=='ace-synth' or '.so' in path.name:
            shutil.copy2(path,destination/path.name)
    print('Installed CPU checkpoint engine:',destination)

if __name__=='__main__':main()
