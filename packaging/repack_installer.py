"""Update public app code in a checksum-pinned, fully verified offline installer.

Never reads app data, settings, user recordings, or private trained models.
"""
import argparse
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
sys.path.insert(0,str(HERE.parent))
import install as installer
from build_installer import APP,MODEL_FILES,copy_file,digest,finish_bundle
from build_source import source_files


def repack(base,expected_sha256,stage,output):
    if stage.exists():raise ValueError('Use a new staging directory.')
    if base.resolve()==output.resolve():raise ValueError('Keep the verified base installer unchanged.')
    print('Verifying trusted base installer checksum',flush=True)
    if digest(base)!=expected_sha256:raise ValueError('The base installer checksum does not match.')
    stage.mkdir(parents=True)
    print('Extracting and verifying all base package files',flush=True)
    with base.open('rb') as stream:
        installer.locate_payload(stream);installer.safe_extract(stream,stage)
    payload=stage/'payload';old=installer.verify(payload)
    if old['private_recordings_included'] or old['personal_voice_models_included'] or old['network_required']:
        raise ValueError('The base package is not an offline public-assets-only installer.')
    for row in old['files']:
        relative=row['path'];path=Path(relative)
        if path.parts[0] in {'data','state','results'}:raise ValueError('Private data in base package.')
        if path.suffix.lower() in {'.pth','.pt','.th','.bin','.gguf','.index'} and not relative.startswith('runtime/') and relative not in MODEL_FILES:
            raise ValueError('Unallowlisted base model: '+relative)
    print('Updating allowlisted public source; retaining verified models and runtime',flush=True)
    updated=set()
    for source in source_files():
        relative=source.relative_to(APP).as_posix()
        if relative.startswith(('engines/','runtime/','data/','state/')):
            raise ValueError('Source allowlist must not modify model or runtime assets.')
        copy_file(source,payload/relative);updated.add(relative)
    # Compare every retained asset with the trusted base, not just its filename.
    for row in old['files']:
        if row['path'] in updated:continue
        file=payload/row['path']
        if 'link' in row:
            if not file.is_symlink() or file.readlink().as_posix()!=row['link']:
                raise ValueError('Retained runtime link changed.')
        elif digest(file)!=row['sha256']:raise ValueError('Retained asset changed: '+row['path'])
    finish_bundle(payload,output)
    provenance={'base_installer':base.name,'base_sha256':expected_sha256,
                'base_files_verified':len(old['files']),'retained_models_and_runtime_unchanged':True,
                'public_source_files_updated':len(updated),'user_data_copied':False}
    output.with_suffix('.provenance.json').write_text(json.dumps(provenance,indent=2)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-installer',type=Path,required=True)
    parser.add_argument('--base-sha256',required=True)
    parser.add_argument('--stage',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    repack(args.base_installer,args.base_sha256,args.stage,args.output)
