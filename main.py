from pathlib import Path
import argparse,json,threading,urllib.request,webbrowser
from ai4ay.storage import Library
from ai4ay.jobs import Jobs
from ai4ay.exporting import Exporter
from ai4ay.server import make_server
from ai4ay.instance import InstanceLock

def main():
    root=Path(__file__).resolve().parent
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8878);parser.add_argument('--data',type=Path,default=root/'data');parser.add_argument('--open',action='store_true');args=parser.parse_args()
    url=f'http://127.0.0.1:{args.port}/'
    try:
        with urllib.request.urlopen(url+'api/health',timeout=.5) as response:health=json.load(response)
        if health.get('app') in {'AI4AY','MusicLab'} and health.get('dataDir')==str(args.data.resolve()):
            if args.open:webbrowser.open(url)
            print('AI4AY already running:',url);return
    except Exception:pass
    instance=InstanceLock(args.data.resolve())
    library=Library(args.data);jobs=Jobs(root,library);exports=Exporter(root,library)
    try:server=make_server(root,library,jobs,exports,args.port)
    except OSError:
        jobs.close();raise SystemExit(f'Port {args.port} is occupied. Choose another: python main.py --port 8880 --open')
    print('AI4AY:',url,flush=True)
    if args.open:threading.Timer(.25,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:jobs.close();server.server_close();instance.close()

if __name__=='__main__':main()
