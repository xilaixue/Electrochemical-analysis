"""Offline loopback contract test. No connection to Archive. Run after install."""
import os,sys,threading,urllib.request as U,urllib.error,time,json,tempfile
from pathlib import Path
src=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent/'.opencode/skills/analyze-biologic'
sys.path[:0]=[str(src/'scripts'),str(src/'packages')]
import main
from jobs import Store,IntranetError
from service import create_server
from verify import samples
from gateway import Gateway
class Simulated(Gateway):
    def __init__(self,home):
        super().__init__(home)
        self.cfg={'mapping_confirmed':True,'scope':'DEMO','enable_write':True,'commit':{'path':'/test'},'nas_roots':[str(self.home/'inbox')]}
        self.nwrite=0;self.ver='v1'
    def request(self,name,params=None,body=None,idem=None):
        if name=='dictionary':return {'version':self.ver,'rules':[{'pattern':r'(?P<id>DEMO-\d+)'}],'aliases':{'DEMO-01':['A001'],'DEMO-99':['A001','A002']}}
        if name=='cells':
            if params['id']=='BAD':raise IntranetError('offline')
            if params['id']=='DUP':return [{'id':'DUP'},{'id':'DUP'}]
            return [{'id':'A001','cathode':'demo'}] if params['id']=='A001' else []
        if name=='files':return [dict(cell_id='A001',name='DEMO-01_PEIS.mpr',file_id='o1'),dict(cell_id='A001',name='DEMO-01_PEIS.mpr',file_id='n1',path=str(self.home/'inbox'/'DEMO-01_PEIS.mpr'))]
        if name=='download':return (self.home/'inbox'/'DEMO-01_PEIS.mpr').read_bytes()
        if name=='commit':
            self.nwrite+=1
            if not idem or not body:raise AssertionError
            return {'receipt':'local-test-only','cell_id':body['record']['metadata']['cell_id']}
        raise AssertionError(name)
def test():
    count=[]
    def expect(name,b):
        if not b:raise AssertionError(name)
        count.append(name)
    with tempfile.TemporaryDirectory() as root:
        store=Store(root);store.db=Simulated(Path(root))
        folder=store.home/'inbox';samples(folder)
        for label,ident in [('ambiguous','DUP'),('unavailable','BAD'),('missing','ABC')]:
            expect(label,store.db.lookup('sample.mpr',ident)['status']==label)
        expect('aliases',store.db.lookup('DEMO-99_C01.mpr')['status']=='ambiguous')
        http=create_server(store,0)
        t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
        def req(path,data=None,code=200,auth=True):
            binary=isinstance(data,bytes)
            h={'Content-Type':'application/octet-stream' if binary else 'application/json'}
            if auth:h['Authorization']='Bearer '+http.app.api_key
            url='http://127.0.0.1:'+str(http.server_port)+'/api/v1/'+path
            try:
                with U.urlopen(U.Request(url,data=data if binary else (json.dumps(data).encode() if data is not None else None),headers=h),timeout=30) as resp:
                    result=json.load(resp);actual=resp.status
            except urllib.error.HTTPError as ex:actual=ex.code;result=json.load(ex)
            if actual!=code:raise AssertionError((path,actual,result))
            return result
        def wait(x):
            for _ in range(600):
                result=req('runs/'+x)
                if result['state'] in ('done','failed'):return result
                time.sleep(.1)
            raise TimeoutError
        try:
            expect('auth',bool(req('meta',code=401,auth=False)['error']))
            expect('index',len(req('files?cell_id=A001')['files'])==2)
            for k in ('n1','o1'):
                x=req('runs',{'source':dict(kind='archive',cell_id='A001',file_id=k),'settings':{'model':'R0-RQ'}},202)['run_id']
                r=wait(x);expect('file '+k,r.get('result',{}).get('link',{}).get('status')=='matched')
            u=req('uploads?name=DEMO-02_GITT.mpt',(folder/'DEMO-02_GITT.mpt').read_bytes(),201)
            x=req('runs',{'source':{'kind':'upload','upload_id':u['upload_id']}},202)['run_id']
            expect('unmatched',wait(x)['result']['link']['status']=='missing')
            message=req('runs/'+x+'/message')
            expect('chat message',message['meta']['run_id']==x and message['meta']['fields'][0]['key']=='cell_id')
            req('chat',dict(action='commit'),400)
            expect('chat cannot commit',store.db.nwrite==0)
            sample=req('chat',dict(action='demo',sample='CV'))
            expect('chat demo',sample['meta']['synthetic'] and sample['meta']['method']=='CV')
            expect('HTTP method basis',sample['meta']['method_basis']==wait(sample['meta']['run_id'])['result']['method_basis'])
            req('runs/'+sample['meta']['run_id']+'/drafts',{'values':{}},400)
            expect('chat demo no write',store.db.nwrite==0)
            series=req('chat',dict(action='demo',sample='EIS_MULTI'))
            expect('HTTP global result',series['meta']['global_fit']['free']==10 and len(series['meta']['conditions'])==3)
            pending=req('chat',dict(action='revise',run_id=series['meta']['run_id'],params={'fixed':{'Q1_S_s^n':.14}}))
            expect('HTTP lock pending',pending['meta']['status']=='needs_input' and pending['meta']['awaiting_fixed'])
            locked=req('chat',dict(action='revise',run_id=pending['meta']['run_id'],params={'confirm_fixed':True}))
            expect('HTTP lock confirmation',locked['meta']['global_fit']['free']==7)
            a='runs/'+x
            patch=req(a+'/suggest',{'prompt':'第 2 段改用 10 到 60 秒拟合'})['patch']
            rev=req(a+'/revise',{'patch':patch},202)
            r=wait(rev['run_id'])['result']
            orig=wait(x)['result']['tables']['pulses'];new=r['tables']['pulses']
            expect('window',len(new)==3 and new[0]==orig[0] and new[2]==orig[2] and
                   new[1]['manual_window'] and (new[1]['start_s'],new[1]['end_s'])==(10,60))
            post={'values':{'cell_id':'DEMO-02','project':'demo','sample_type':'demo'}}
            d=req(a+'/drafts',post,201);expect('pending only',store.db.nwrite==0)
            endpoint='drafts/'+d['draft_id']+'/commit'
            req(endpoint,{'reviewed':False},400)
            expect('no automatic write',store.db.nwrite==0)
            d=req(a+'/drafts',post,201);store.db.ver='v2'
            req(endpoint,dict(approval_nonce=d['approval_nonce'],confirmation='确认入库 DEMO-02',reviewed=True),400)
            expect('dictionary changed',store.db.nwrite==0)
            store.db.ver='v1';d=req(a+'/drafts',post,201)
            ack=req(endpoint,dict(approval_nonce=d['approval_nonce'],confirmation='确认入库 DEMO-02',reviewed=True))
            expect('simulated approval',ack['status']=='committed' and store.db.nwrite==1)
            req(endpoint,dict(approval_nonce=d['approval_nonce'],confirmation='确认入库 DEMO-02',reviewed=True),400)
            expect('no replay',store.db.nwrite==1)
            bad=req('runs',{'source':dict(kind='local',path=str(Path(root)/'uploads'/u['upload_id']/'source.mpt'))},202)
            expect('outside inbox refused',wait(bad['run_id'])['state']=='failed')
        finally:http.shutdown();http.server_close();http.app.queue.shutdown()
    print(len(count),'passed',count)
if __name__=='__main__':test()
