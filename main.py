from pathlib import Path
import argparse,json,threading,urllib.request,webbrowser
from musiclab.storage import Library
from musiclab.jobs import Jobs
from musiclab.exporting import Exporter
from musiclab.server import make_server
from musiclab.instance import InstanceLock

def main():
    root=Path(__file__).resolve().parent
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8878);parser.add_argument('--data',type=Path,default=root/'data');parser.add_argument('--open',action='store_true');args=parser.parse_args()
    url=f'http://127.0.0.1:{args.port}/'
    try:
        with urllib.request.urlopen(url+'api/health',timeout=.5) as response:health=json.load(response)
        if health.get('app')=='MusicLab' and health.get('dataDir')==str(args.data.resolve()):
            if args.open:webbrowser.open(url)
            print('MusicLab already running:',url);return
    except Exception:pass
    instance=InstanceLock(args.data.resolve())
    library=Library(args.data);jobs=Jobs(root,library);exports=Exporter(root,library)
    try:server=make_server(root,library,jobs,exports,args.port)
    except OSError:
        jobs.close();raise SystemExit(f'Port {args.port} is occupied. Choose another: python main.py --port 8880 --open')
    print('MusicLab:',url,flush=True)
    if args.open:threading.Timer(.25,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:jobs.close();server.server_close();instance.close()

if __name__=='__main__':main()
