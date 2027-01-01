"""End-to-end workflow checks, only synthetic files and a temporary local review log."""
from pathlib import Path
import sys,tempfile,json,secrets,os,threading
import urllib.request,urllib.error
sys.path.insert(0,str(Path(__file__).resolve().parent/'.opencode/skills/analyze-biologic/scripts'))
from agent_bridge import Conversation
from verify import samples
from openpyxl import load_workbook
from chat import check
import expert,service
passed=[]
def ok(label,condition):
    if not condition:raise AssertionError(label)
    passed.append(label)

def refuse(label,f):
    try:f()
    except (ValueError,FileNotFoundError):passed.append(label);return
    raise AssertionError(label)

def run(root):
    c=Conversation(root,'/chat/results');s=c.store
    p=s.home/'inbox';samples(p)
    a=c.demo('跑一组合成批量分析')
    x=a['meta']['run_id']
    ok('four independent demos',a['type']=='batch' and len(a['meta']['items'])==4 and a['meta']['synthetic'])
    ok('batch no automatic geometry',a['meta']['pending']==[2,3])
    ok('exception list',c.tool(dict(action='queue'),reply_to=x)['meta']['pending']==[2,3])
    ok('rendered batch',c.completed(dict(type='tool',tool='biologic_analyze',state=dict(status='completed',
        output='text\n\n[biologic_context] '+json.dumps(dict(type='batch',run_id=x)))))['meta']['run_id']==x)
    raw=c.tool(dict(action='show',index=2,quick=True),reply_to=x)
    ok('compact view',len(raw['markdown'].split('![')[0])<270 and '扩散系数' in raw['markdown'])
    r=c.tool(dict(action='revise',index=2,params=dict(method='GITT',system='insertion_half',length_um=10,
        confirm_titration=True,planar_confirmed=True)),reply_to=x)
    ok('single item revision',r['meta']['parent_id']==raw['meta']['run_id'] and r['meta']['decisions'][0]['route']=='early_sqrt')
    refuse('synthetic never enters archive',lambda:s.draft(r['meta']['run_id'],{}))
    refuse('bad index',lambda:c.tool(dict(action='show',index=5),reply_to=x))
    refuse('no batch revision by accident',lambda:c.tool(dict(action='revise',params={'smooth':13}),reply_to=x))
    refuse('no blanket geometry',lambda:c.tool(dict(action='demo',sample='BATCH',params={'length_um':10})))
    refuse('no nested batches',lambda:check(dict(action='batch',items=[dict(kind='collection')])))
    refuse('no automatic approval',lambda:check(dict(action='review',decision='accept',run_id=x)))
    refuse('other conversation',lambda:Conversation(Path(root)/'other').tool(dict(action='queue'),reply_to=x))
    cv=(p/'DEMO-04_CV.mpt').read_bytes()
    b=c.analyze_attachments([('=study.mpt',cv),('bad.mpr',b'truncated'),('copy.mpt',cv)])
    z=b['meta']['run_id'];rows=s.result(z)['tables']['batch']
    ok('file failure isolated',[v['status'] for v in rows]==['ready','failed','ready'])
    ok('duplicate flag',rows[2]['duplicate_of']==1 and rows[2]['grade']=='review')
    ok('controlled links',all(f['url'].startswith('/chat/results/'+z+'/files/') for f in b['artifacts']))
    refuse('failed child not substituted',lambda:c.tool(dict(action='show',index=2),reply_to=z))
    wb=load_workbook(c.artifact(z,'analysis.xlsx'),read_only=True)
    ok('spreadsheet literal text',wb.active['B2'].data_type=='s' and wb.active['B2'].value.startswith('='))
    wb.close()
    v=c.analyze_attachments([(f'a.{w}',(p/f'DEMO-01_PEIS.{w}').read_bytes()) for w in ('mpt','mpr')],{'model':'R0-RQ'})
    ok('pair is one analysis',v['meta']['comparison']=='PASS' and v['meta']['method']=='EIS')
    def feedback(y,decision):
        state=expert.snapshot(s,y)
        return dict(reviewer='tester',reason='核查基线与窗口',decision=decision,revision=state['revision'],result_hash=state['result_hash'])
    refuse('no accepting a withheld D',lambda:expert.record(s,raw['meta']['run_id'],**feedback(raw['meta']['run_id'],'accept')))
    y=rows[0]['run_id'];form=feedback(y,'changes')
    state=expert.record(s,y,**form)
    ok('stored feedback',state['status']=='changes' and expert.snapshot(Conversation(root).store,y)==state)
    refuse('stale write',lambda:expert.record(s,y,**form))
    refuse('review prevents draft',lambda:s.draft(y,{}))
    ok('reopened queue',1 in c.tool(dict(action='queue'),reply_to=z)['meta']['pending'])
    newer=c.tool(dict(action='revise',params={'baseline':'linear'}),reply_to=y)
    ok('review never inherited',newer['meta']['expert']['status']=='pending' and '尚未复核' in newer['markdown'])
    old=os.environ.get('BIOLOGIC_REVIEW_KEY');key=secrets.token_hex(24);os.environ['BIOLOGIC_REVIEW_KEY']=key
    server=service.create_server(s,0)
    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
    def req(endpoint,form=None,auth=False):
        headers={'Authorization':'Bearer '+server.app.api_key,'Content-Type':'application/json'}
        if auth:headers['X-Review-Key']=key
        q=urllib.request.Request(f'http://127.0.0.1:{server.server_port}/api/v1/'+endpoint,
            data=json.dumps(form).encode() if form else None,headers=headers)
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(q) as r:return r.status,json.load(r)
        except urllib.error.HTTPError as e:return e.code,None
    try:
        route='runs/'+y+'/reviews'
        ok('HTTP history',req(route)[1]['revision']==1)
        form=feedback(y,'reject')
        ok('HTTP separate credential',req(route,form)[0]==403)
        ok('HTTP reviewer',req(route,form,True)[1]['status']=='reject')
        ok('HTTP log persists',req(route)[1]['revision']==2)
        ok('HTTP optimistic lock',req(route,form,True)[0]==400)
        ok('HTTP batch result',len(req('runs/'+z)[1]['result']['tables']['batch'])==3)
        ok('HTTP queue',len(req('chat',dict(action='queue',run_id=z))[1]['meta']['items'])==3)
    finally:
        server.shutdown();server.server_close();server.app.queue.shutdown();th.join()
        if old is None:os.environ.pop('BIOLOGIC_REVIEW_KEY',None)
        else:os.environ['BIOLOGIC_REVIEW_KEY']=old
    with (s.folder(y)/'result.json').open('ab') as f:f.write(b'\n')
    ok('review detects file change',expert.snapshot(s,y)['status']=='stale')
    print('Passed',len(passed),'workflow checks')

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:run(folder)
