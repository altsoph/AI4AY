"""Prepare independent local runtimes, optionally reusing the existing music lab."""
from pathlib import Path
import argparse,json,os,shutil,subprocess,sys

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data'

def copy_tree(source,dest,link_weights=False):
    for path in source.rglob('*'):
        if '__pycache__' in path.parts:continue
        target=dest/path.relative_to(source)
        if path.is_dir():target.mkdir(parents=True,exist_ok=True);continue
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists():continue
        if link_weights and path.suffix=='.safetensors':
            try:os.link(path,target);continue
            except OSError:pass
        shutil.copy2(path,target)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--reuse-from',type=Path);args=parser.parse_args()
    DATA.mkdir(exist_ok=True);(ROOT/'.runtime').mkdir(exist_ok=True)
    if args.reuse_from:
        source=args.reuse_from.resolve()/'local/music-lab'
        if not (source/'public/manifest.json').exists():raise SystemExit('Existing library not found')
        for name in ['vendor','model','ace/checkpoints']:
            copy_tree(source/name,DATA/name,link_weights=True)
        if not (DATA/'public/manifest.json').exists():
            for name in ['public','generated']:
                copy_tree(source/name,DATA/name)
            for path in source.glob('revision-*'):
                if path.is_dir():copy_tree(path,DATA/path.name)
            for name in ['feedback.json','feedback-history.ndjson']:
                if (source/name).exists():shutil.copy2(source/name,DATA/name)
    for name in ['node','ffmpeg','ffprobe']:
        executable=shutil.which(name)
        # Chocolatey shims point outside their directory. Copy the real binaries.
        if name.startswith('ff') and os.name=='nt':
            real=Path('C:/ProgramData/chocolatey/lib/ffmpeg/tools/ffmpeg/bin')/(name+'.exe')
            if real.exists():executable=str(real)
        target=ROOT/'.runtime'/(name+('.exe' if os.name=='nt' else ''))
        if not target.exists():
            if not executable:raise SystemExit(f'Install {name}, then run bootstrap again')
            shutil.copy2(executable,target)
    for model in ['sky','ace']:
        env=ROOT/('.venv-'+model)
        if not env.exists():subprocess.run(['uv','venv','--python','3.11',str(env)],check=True)
        python=env/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
        lines=(ROOT/'tools/generation'/f'requirements-{model}-lock.txt').read_text(encoding='utf8').splitlines()
        cuda=[line for line in lines if line.startswith(('torch==','torchaudio=='))]
        if args.reuse_from:
            wheel=next((args.reuse_from.resolve()/'local/music-lab/wheels').glob('torch-2.5.1+cu121-cp311-cp311-win_amd64.whl'),None)
            if wheel:
                subprocess.run(['uv','pip','install','--python',str(python),'--no-deps',str(wheel)],check=True)
                cuda=[line for line in cuda if not line.startswith('torch==')]
        if cuda:subprocess.run(['uv','pip','install','--python',str(python),'--no-deps','--index-url','https://download.pytorch.org/whl/cu121',*cuda],check=True)
        remaining=ROOT/'.runtime'/f'{model}-requirements.txt';remaining.write_text('\n'.join(line for line in lines if not line.startswith(('torch==','torchaudio==')))+'\n',encoding='utf8')
        subprocess.run(['uv','pip','install','--python',str(python),'--no-deps','-r',str(remaining)],check=True)
    vendors=[('midi-model','https://github.com/SkyTNT/midi-model','f504d5cb58f769ab0f2909c679238f6621034573'),('ACE-Step-1.5','https://github.com/ACE-Music/ACE-Step-1.5','ca1e85fe9430179831e6bc6be790c332190a3866'),('ayumi-js','https://github.com/alexanderk23/ayumi-js','3a1fb9120cc2c5ef8f538af59b46701e4c2305bb')]
    for folder,url,commit in vendors:
        target=DATA/'vendor'/folder
        if not target.exists():subprocess.run(['git','clone',url,str(target)],check=True);subprocess.run(['git','-C',str(target),'checkout',commit],check=True)
    for model,script in [('sky','download_model.py'),('ace','download_ace.py')]:
        python=ROOT/('.venv-'+model)/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
        subprocess.run([str(python),str(ROOT/'tools/generation'/script)],cwd=ROOT,check=True)
    print('Ready. Run: python main.py --open',flush=True)

if __name__=='__main__':main()
