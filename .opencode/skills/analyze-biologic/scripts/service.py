"""Loopback HTTP adapter for one trusted Windows user. No listening on the LAN."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import concurrent.futures as cf
import secrets,threading,json,sys,os
from urllib.parse import urlsplit,parse_qs
from pathlib import Path
from jobs import Store,ident,uid,suggest,FILES,IntranetError
from analysis_engine import ENUM,DEFAULT,brief,clean
from gateway import DEFAULT_FIELDS

def public_error(exc):
    if isinstance(exc,IntranetError):return str(exc)
    if isinstance(exc,(ValueError,TypeError,KeyError,IndexError)):return '请核对输入和参数。'+str(exc)[:280]
    if isinstance(exc,OSError):return '无法读写文件。请检查服务端路径、权限与文件是否完整。'
    return '分析失败，请检查本机诊断日志或在命令行复算。'+type(exc).__name__

class Application:
    def __init__(self,store):
        self.store=store;self.queue=cf.ThreadPoolExecutor(max_workers=1);self.tasks={};self.lock=threading.Lock()
        self.api_key=os.environ.get('BIOLOGIC_API_KEY') or secrets.token_urlsafe(32)
        if len(self.api_key)<20:raise ValueError('BIOLOGIC_API_KEY 长度不足')
        self.capabilities={}
    def submit(self,body,parent=None):
        x=uid()
        with self.lock:
            self.tasks={k:v for k,v in self.tasks.items() if not v.done() or v.exception()}
            if sum(not f.done() for f in self.tasks.values())>=12:raise ValueError('队列已满，请稍后再试')
            self.tasks[x]=self.queue.submit(self.store.run,body,False,parent,x)
        return {'run_id':x,'state':'queued'}
    def read(self,x):
        with self.lock:f=self.tasks.get(ident(x))
        if f is not None:
            if not f.done():return {'run_id':x,'state':'running' if f.running() else 'queued'}
            if f.exception():return {'run_id':x,'state':'failed','error':public_error(f.exception())}
        r=self.store.result(x)
        data=brief(r,60);data.update(settings=r['settings'],columns=r['columns'])
        focus=r['settings'].get('plot_segment')
        if focus:
            for tab in ('eis','pulses','pitt','branches'):
                for line in r['tables'].get(tab,[])[60:]:
                    if line.get('spectrum',line.get('step',line.get('branch')))==focus:data['tables'][tab].append(line)
        return {'state':'done','result':data}

class Handler(BaseHTTPRequestHandler):
    server_version='BioLogicLab/1'
    def log_message(self,*a):pass
    def reply(self,status,data,mime='application/json',download=None):
        if mime=='application/json':data=json.dumps(clean(data),ensure_ascii=False,allow_nan=False).encode()
        self.send_response(status);self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; frame-ancestors 'self'; object-src 'none'; base-uri 'none'")
        if download:self.send_header('Content-Disposition','attachment; filename="'+download+'"')
        self.end_headers();self.wfile.write(data)
    def do_GET(self):self.handle_route(False)
    def do_POST(self):self.handle_route(True)
    def handle_route(self,post):
        try:return self.route(post)
        except (BrokenPipeError,ConnectionResetError):return
        except Exception as e:
            self.reply(404 if isinstance(e,FileNotFoundError) else 502 if isinstance(e,IntranetError) else 400,{'error':public_error(e)})
    def route(self,post):
        u=urlsplit(self.path);p=u.path;args=parse_qs(u.query)
        app=self.server.app;st=app.store
        hosts=['127.0.0.1:'+str(self.server.server_port),'localhost:'+str(self.server.server_port)]
        if self.headers.get('Host') not in hosts:return self.reply(403,{'error':'Host rejected'})
        if self.headers.get('Origin') not in [None]+['http://'+h for h in hosts]:return self.reply(403,{'error':'Origin rejected'})
        if not secrets.compare_digest(self.headers.get('Authorization',''),'Bearer '+app.api_key):return self.reply(401,{'error':'缺少有效的后端服务凭据。'})
        if not p.startswith('/api/v1/'):return self.reply(404,{'error':'未找到接口'})
        parts=p[8:].strip('/').split('/')
        if not post:
            if parts==['meta']:
                return self.reply(200,dict(options=ENUM,defaults=DEFAULT,archive=st.db.enabled,write=st.db.writable,fields=DEFAULT_FIELDS,
                     prompt='internal_opencode' if st.db.cfg.get('prompt',{}).get('path') else 'offline_rules'))
            if parts==['files']:
                rows=st.db.files(args['cell_id'][0])
                return self.reply(200,{'files':[{k:x[k] for k in ('file_id','cell_id','name')} for x in rows]})
            if len(parts)==2 and parts[0]=='runs':return self.reply(200,app.read(parts[1]))
            if len(parts)==3 and parts[0]=='runs' and parts[2]=='reviews':
                from expert import snapshot
                return self.reply(200,snapshot(st,parts[1]))
            if len(parts)==3 and parts[0]=='runs' and parts[2]=='message':
                from chat import call
                return self.reply(200,call(st,dict(action='show',run_id=parts[1])))
            if len(parts)==4 and parts[0]=='runs' and parts[2]=='files' and parts[3] in FILES:
                name=parts[3];folder=st.folder(parts[1])
                mime={'plot.png':'image/png','result.json':'application/octet-stream','report.html':'text/html; charset=utf-8',
                    'analysis.xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','series.csv':'text/csv; charset=utf-8'}[name]
                return self.reply(200,(folder/name).read_bytes(),mime,name if name!='plot.png' else None)
        else:
            n=int(self.headers.get('Content-Length','0'));upload=parts==['uploads']
            if not 0<n<=(st.db.cfg.get('max_MB',128)*1024**2 if upload else 512000):raise ValueError('文件或请求为空或超出大小上限')
            body=self.rfile.read(n)
            if len(body)!=n:raise ValueError('未收到完整请求')
            if upload:return self.reply(201,st.upload(args['name'][0],body))
            if self.headers.get_content_type()!='application/json':raise ValueError('请提交 JSON')
            data=json.loads(body)
            if not isinstance(data,dict):raise ValueError('请求须为 JSON 对象')
            if parts==['chat']:
                from chat import call
                # Synchronous adapter for backends that dispatch OpenCode tool calls directly.
                return self.reply(200,app.queue.submit(call,st,data).result())
            if parts==['runs']:return self.reply(202,app.submit(data))
            if len(parts)==3 and parts[0]=='runs':
                x=ident(parts[1]);action=parts[2]
                if action=='reviews':
                    from expert import record
                    key=os.environ.get('BIOLOGIC_REVIEW_KEY','')
                    if len(key)<24 or key==app.api_key or not secrets.compare_digest(self.headers.get('X-Review-Key',''),key):
                        return self.reply(403,{'error':'复核仅限独立授权的人工操作'})
                    if set(data)!={'reviewer','reason','decision','result_hash','revision'}:raise ValueError('复核字段不完整')
                    return self.reply(201,record(st,x,**data))
                if action=='suggest':return self.reply(200,suggest(st,x,data['prompt']))
                if action=='revise':return self.reply(202,app.submit(data,x))
                if action=='drafts':
                    d=st.draft(x,data['values'])
                    if d['can_write']:
                        nonce=secrets.token_urlsafe(24)
                        app.capabilities[d['draft_id']]=nonce;d['approval_nonce']=nonce
                    return self.reply(201,d)
            if len(parts)==3 and parts[0]=='drafts' and parts[2]=='commit':
                draft=ident(parts[1]);nonce=app.capabilities.pop(draft,None)
                if not nonce or data.get('reviewed') is not True or not secrets.compare_digest(str(data.get('approval_nonce','')),nonce):
                    raise ValueError('请先在网页核对草稿并人工确认')
                return self.reply(200,st.commit(draft,data['confirmation']))
        self.reply(404,{'error':'未找到接口'})

def create_server(store,port):
    s=ThreadingHTTPServer(('127.0.0.1',port),Handler);s.app=Application(store)
    return s
def serve(port):
    if not os.environ.get('BIOLOGIC_API_KEY'):raise ValueError('可选 HTTP 服务需要由宿主配置 BIOLOGIC_API_KEY')
    server=create_server(Store(),port)
    print('已启动本机 API，端口',server.server_port,flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close();server.app.queue.shutdown(wait=False,cancel_futures=True)
