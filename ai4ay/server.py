from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote,urlsplit
import json,mimetypes,os,re
from .storage import AppError

def make_server(root,library,jobs,exports,port):
    root=Path(root)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,fmt,*args):
            if str(args[1] if len(args)>1 else '').startswith(('4','5')):super().log_message(fmt,*args)
        def json(self,status,value):
            data=json.dumps(value,ensure_ascii=False).encode('utf8');self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers()
            if self.command!='HEAD':self.wfile.write(data)
        def body(self):
            if not self.headers.get('Content-Type','').startswith('application/json'):raise AppError(415,'Требуется JSON')
            try:size=int(self.headers.get('Content-Length','0'))
            except ValueError:raise AppError(400,'Некорректная длина запроса')
            if not 0<size<=100000:raise AppError(413,'Запрос слишком большой')
            try:value=json.loads(self.rfile.read(size))
            except (ValueError,UnicodeDecodeError):raise AppError(400,'Некорректный JSON')
            if not isinstance(value,dict):raise AppError(400,'Ожидается объект JSON')
            return value
        def file(self,path,download=False):
            if not path.is_file():raise AppError(404,'Файл не найден')
            size=path.stat().st_size;start=0;end=size-1;status=200
            ranged=self.headers.get('Range')
            if ranged:
                m=re.fullmatch(r'bytes=(\d*)-(\d*)',ranged)
                if not m or not any(m.groups()):raise AppError(416,'Некорректный диапазон')
                if m[1]:start=int(m[1]);end=int(m[2]) if m[2] else end
                else:start=max(0,size-int(m[2]))
                end=min(end,size-1)
                if start>end or start>=size:
                    self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.end_headers();return
                status=206
            mime={'.js':'text/javascript; charset=utf-8','.html':'text/html; charset=utf-8','.css':'text/css; charset=utf-8','.json':'application/json; charset=utf-8','.vt2':'text/plain; charset=utf-8','.asm':'text/plain; charset=utf-8','.mid':'audio/midi','.ym':'application/octet-stream','.ayz':'application/octet-stream'}.get(path.suffix,mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
            self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Cache-Control','no-store');self.send_header('Accept-Ranges','bytes');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Length',str(end-start+1))
            if status==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
            if download:self.send_header('Content-Disposition','attachment; filename="'+path.name+'"')
            self.end_headers()
            if self.command=='HEAD':return
            with path.open('rb') as f:
                f.seek(start);remaining=end-start+1
                while remaining:
                    chunk=f.read(min(1024*1024,remaining))
                    if not chunk:break
                    self.wfile.write(chunk);remaining-=len(chunk)
        def dispatch(self):
            host=self.headers.get('Host','')
            if host not in {f'127.0.0.1:{port}',f'localhost:{port}'}:raise AppError(403,'Недопустимый Host')
            if self.command in ['POST','PUT']:
                origin=self.headers.get('Origin')
                if origin and origin!='http://'+host:raise AppError(403,'Origin mismatch')
            path=unquote(urlsplit(self.path).path)
            if self.command in ['GET','HEAD']:
                if path=='/api/health':return self.json(200,dict(app='AI4AY',ok=True,tracks=len(library.manifest()['tracks']),batch=library.manifest()['batch'],dataDir=str(library.data)))
                if path=='/api/feedback':return self.json(200,library.feedback())
                if path=='/api/jobs':return self.json(200,[jobs.with_progress(job) for job in jobs.all()])
                if path=='/api/settings':return self.json(200,dict(presets=jobs.presets,models={m:(root/('.venv-'+m)/('Scripts/python.exe' if os.name=='nt' else 'bin/python')).exists() for m in ['ace','sky']}))
                if path=='/api/templates':return self.json(200,jobs.templates.read())
                if path.startswith('/api/descriptions/'):return self.json(200,library.annotation(path.rsplit('/',1)[1]))
                match=re.fullmatch(r'/api/jobs/(\d{3,6})(/log)?',path)
                if match:
                    state=jobs.with_progress(jobs.get(match[1]))
                    if match[2]:
                        log=library.data/('revision-'+match[1])/'job.log'
                        text=''
                        if log.exists():
                            with log.open('rb') as f:f.seek(max(0,log.stat().st_size-30000));text=f.read().decode('utf8',errors='replace')
                        return self.json(200,dict(text=text))
                    return self.json(200,state)
                if path in ['/','/index.html']:
                    html=(root/'app/ai4ay.html').read_text(encoding='utf8')
                    for marker,name in [('WORKBENCH-CONTROLS','workbench-controls.html'),('TRACK-EXPORT','track-export.html'),('METHOD','method.html')]:html=html.replace('<!--'+marker+'-->',(root/'app'/name).read_text(encoding='utf8'))
                    data=html.encode('utf8');self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers()
                    if self.command!='HEAD':self.wfile.write(data)
                    return
                if path in ['/ai4ay.js','/ai4ay.css','/workbench.js','/workbench.css','/favicon.svg']:return self.file(root/'app'/path[1:])
                if path.startswith('/media/'):
                    name=path[7:]
                    if Path(name).name!=name or '\\' in name or '/' in name:raise AppError(400,'Недопустимое имя файла')
                    return self.file(library.safe_file(name,library.public))
                if path.startswith('/exports/'):
                    name=path[9:]
                    if not re.fullmatch(r'[A-Za-z0-9._-]+\.(zip|mp3|vt2|ayz)',name):raise AppError(400,'Недопустимое имя экспорта')
                    return self.file(library.safe_file(name,exports.directory),download=True)
            elif self.command=='PUT':
                if re.fullmatch(r'/api/templates/[a-zA-Z0-9-]+',path):return self.json(200,jobs.templates.save(self.body(),path.rsplit('/',1)[1]))
                if path.startswith('/api/feedback/'):return self.json(200,library.save_review(path.rsplit('/',1)[1],self.body()))
                if path.startswith('/api/descriptions/'):return self.json(200,library.save_annotation(path.rsplit('/',1)[1],self.body()))
            elif self.command=='POST':
                value=self.body()
                if path=='/api/templates':return self.json(201,jobs.templates.save(value))
                if path=='/api/templates/examples':return self.json(200,jobs.templates.import_examples(value.get('revision')))
                match=re.fullmatch(r'/api/templates/([a-zA-Z0-9-]+)/delete',path)
                if match:return self.json(200,jobs.templates.delete(match[1],value.get('revision')))
                if path=='/api/jobs':return self.json(202,jobs.submit(value))
                match=re.fullmatch(r'/api/jobs/(\d{3,6})/(retry|cancel)',path)
                if match:return self.json(200,getattr(jobs,match[2])(match[1]))
                if path=='/api/mp3':
                    file=exports.mp3(value.get('id'),value.get('mode'));return self.json(200,dict(url='/exports/'+file.name,filename=file.name))
                if path=='/api/vt2':
                    file=exports.vt2(value.get('id'));return self.json(200,dict(url='/exports/'+file.name,filename=file.name))
                if path=='/api/z80':
                    file=exports.z80(value.get('id'));return self.json(200,dict(url='/exports/'+file.name,filename=file.name))
                if path=='/api/exports':
                    file=exports.archive(value.get('ids'));return self.json(200,dict(url='/exports/'+file.name,filename=file.name))
            raise AppError(404,'Не найдено')
        def handle_request(self):
            try:self.dispatch()
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
            except Exception as error:
                try:self.json(getattr(error,'status',500),dict(error=str(error)))
                except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
        do_GET=handle_request;do_HEAD=handle_request;do_POST=handle_request;do_PUT=handle_request
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler);server.daemon_threads=True;return server
