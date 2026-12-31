"""Offline chat acceptance. Never consult the operator's Archive or own result directory."""
from pathlib import Path
import tempfile,sys,json,os,subprocess
ROOT=Path(__file__).resolve().parent
SCRIPT=ROOT/'.opencode/skills/analyze-biologic/scripts'
sys.path.insert(0,str(SCRIPT))
from agent_bridge import Conversation,demo_request
from chat import call,check,process,with_links
from verify import samples
from analysis_engine import obj
P1='跑一组合成 EIS，给我拟合图和参数。'
P2='只保留 1–10000 Hz，改成等权，和上次比较。'
passed=[]
def ok(name,test):
    if not test:raise AssertionError(name)
    passed.append(name)
def refused(name,f):
    try:f()
    except (ValueError,FileNotFoundError):ok(name,True);return
    raise AssertionError(name)
def run(root,quick):
    a=Conversation.scoped(root,'a','cell','1','/agent/results')
    b=Conversation.scoped(root,'a','cell','2')
    c=Conversation.scoped(root,'b','cell','1')
    def blocked(*args,**kwargs):raise AssertionError('合成操作不应访问 Archive')
    a.store.db.lookup=blocked
    ok('no fallback for real data',a.demo('帮我分析上传的EIS') is None and a.demo(P1,has_files=True) is None)
    ok('no invented parent',a.demo(P2) is None)
    ok('no didactic trigger',a.demo('请解释 GITT 合成数据的意义') is None)
    ok('no negation trigger',a.demo('不要跑一组合成 EIS') is None)
    for m in ['EIS','PITT','GITT','CV','CA']:ok(m+' prompt',demo_request('跑一组合成 '+m)==dict(action='demo',sample=m))
    refused('no commit tool',lambda:check(dict(action='commit')))
    refused('no automatic read paths',lambda:check(dict(action='demo',sample='EIS',path='private')))
    refused('missing previous turn',lambda:b.tool(dict(action='revise',params={'weight':'uniform'})))
    # Small known circuit for fast installer test. Full test includes free automatic selection.
    if quick:msg=a.tool(dict(action='demo',sample='EIS',params={'model':'R0-RQ'}))
    else:msg=a.demo(P1)
    x=msg['meta']['run_id'];r=a.store.result(x)
    ok('pair and numerical fit',r['comparison']['status']=='PASS' and r['tables']['eis'][0]['n']==67 and abs(r['tables']['eis'][0]['R0_ohm']-4.2)<.01)
    basis=msg['meta']['method_basis']
    ok('reference in chat and JSON',basis==r['method_basis'] and 'Bard' in msg['markdown'] and '10.1' in basis['sections'] and '2nd ed.' in basis['textbook'])
    from openpyxl import load_workbook
    book=load_workbook(a.artifact(x,'analysis.xlsx'),read_only=True)
    try:
        ok('reference in Excel',book['方法依据']['B3'].value==basis['textbook'])
    finally:book.close()
    ok('reference in HTML',basis['review'] in a.artifact(x,'report.html').read_text(encoding='utf-8'))
    ok('inline PNG',len(msg['artifacts'])==5 and '/files/plot.png)' in msg['markdown'] and a.artifact(x,'plot.png').read_bytes()[:4]==b'\x89PNG')
    ok('attachment manifest',all(a.artifact(x,v['name']).is_file() for v in msg['artifacts']))
    refused('no private files',lambda:a.artifact(x,'_private.json'))
    refused('unsafe base',lambda:with_links(msg,'//not-here'))
    refused('cross thread',lambda:b.artifact(x,'analysis.xlsx'))
    refused('cross user',lambda:c.tool(dict(action='show'),reply_to=x))
    refused('synthetic draft',lambda:a.tool(dict(action='draft',values={'cell_id':'001'}),reply_to=x))
    refused('synthetic binding',lambda:a.tool(dict(action='revise',cell_id='001'),reply_to=x))
    refused('wrong parent',lambda:a.tool(dict(action='show',run_id='0'*24),reply_to=x))
    new=a.demo(P2,reply_to=x);y=new['meta']['run_id'];v=a.store.result(y);line=v['tables']['eis'][0]
    ok('immutable parent',v['sha256']==r['sha256'] and v['parent_id']==x and a.store.result(x)==r)
    ok('points and weight',line['n']==38 and line['excluded']==29 and line['weight']=='uniform')
    ok('comparison message','上次' in new['markdown'] and '38 / 29' in new['markdown'] and '判断哪个版本' in new['markdown'])
    ok('original pair preserved',v['comparison']['status']=='PASS' and v['comparison']['reference_sha256']==r['comparison']['reference_sha256'])
    ok('bridge ignores unrelated events',a.completed(dict(type='text',tool='biologic_analyze')) is None)
    # A real stdio client exchange with a fresh process, including a rejected write request.
    requests=[('initialize',{'protocolVersion':'2025-06-18'}),('notifications/initialized',{}),('tools/list',{}),
              ('tools/call',dict(name='analyze',arguments=dict(action='show',run_id=y))),
              ('tools/call',dict(name='analyze',arguments=dict(action='commit')))]
    data=b''.join((json.dumps({'jsonrpc':'2.0','method':m,'params':p,**({} if m.startswith('notifications') else {'id':i})})+'\n').encode() for i,(m,p) in enumerate(requests))
    env={**os.environ,'BIOLOGIC_HOME':str(a.store.home),'BIOLOGIC_CHAT_ARTIFACT_BASE':''}
    q=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(SCRIPT/'chat.py')],env=env,input=data,capture_output=True,timeout=140,check=True)
    records=[json.loads(line)['result'] for line in q.stdout.splitlines()]
    ok('MCP catalog',len(records)==4 and records[1]['tools'][0]['name']=='analyze')
    ok('MCP structured + text',records[2]['structuredContent']['meta']['run_id']==y and '38 / 29' in records[2]['content'][0]['text'])
    ok('MCP write rejected',records[3]['isError'])
    replay=a.completed(dict(type='tool',tool='biologic_analyze',state=dict(status='completed',output=records[2]['content'][0]['text'])))
    ok('existing message adapter',replay==new)
    if quick:return
    for m in ['GITT','PITT','CV']:
        result=a.demo('跑一组合成 '+m)
        ok(m+' measured output',result['meta']['method']==m and result['meta']['synthetic'] and 'plot.png' in result['markdown'])
        if m!='CV':ok(m+' hold D','未签发扩散系数' in result['markdown'])
        else:ok('two CV peaks','200' in result['markdown'] and '3.6' in result['markdown'])
    ca=a.tool(dict(action='demo',sample='CA',params={'cottrell_window_s':[1.,10.]}))
    ok('CA inline Cottrell',ca['meta']['method']=='CA' and '0.12' in ca['markdown'] and '0.005' in ca['markdown'] and 'plot.png' in ca['markdown'])
    folder=b.store.home/'inbox';samples(folder)
    mp=folder/'DEMO-01_PEIS.mpr';ref=mp.with_suffix('.mpt')
    src=b.attachment(mp.name,mp.read_bytes(),(ref.name,ref.read_bytes()))
    received=b.tool(dict(action='analyze',source=src,params={'model':'R0-RQ'}))
    ok('paired uploaded files',not received['meta']['synthetic'] and received['meta']['comparison']=='PASS')
    target=received['meta']['run_id']
    ok('demo parser never revises real measurements',b.demo(P2,reply_to=target) is None)
    refused('upload is scoped',lambda:c.tool(dict(action='analyze',source=src)))
    bad=b.attachment(mp.name,mp.read_bytes(),(ref.name,ref.read_bytes().replace(b'-Im(Z)',b'Im(Z)')))
    blocked=b.tool(dict(action='analyze',source=bad))
    ok('reject sign mismatch',blocked['meta']['status']=='blocked' and '差异' in blocked['markdown'] and not any(i['role']=='image' for i in blocked['artifacts']))
    ok('blocked result has no method claim','method_basis' not in blocked['meta'])
    badpath=mp.parent.parent/'outside.mpr';badpath.write_bytes(mp.read_bytes())
    refused('allowed directories',lambda:b.tool(dict(action='analyze',source={'kind':'local','path':str(badpath)})))
    g=b.tool(dict(action='analyze',source={'kind':'local','path':'DEMO-02_GITT.mpt'}))
    ok('local input',g['meta']['method']=='GITT' and g['meta']['status']=='review')
    shifted=b.tool(dict(action='revise',params={'segments':{'2':{'gitt_window_s':[10,60]}}}),reply_to=g['meta']['run_id'])
    pulses=b.store.result(shifted['meta']['run_id'])['tables']['pulses']
    original=b.store.result(g['meta']['run_id'])['tables']['pulses']
    ok('selected pulse only',len(pulses)==3 and pulses[0]==original[0] and pulses[2]==original[2]
       and pulses[1]['manual_window'] and (pulses[1]['start_s'],pulses[1]['end_s'])==(10,60))
    (folder/'DEMO-02_GITT.mpt').write_bytes(b'changed')
    refused('changed source',lambda:b.tool(dict(action='revise',params={'smooth':5}),reply_to=g['meta']['run_id']))
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as test:run(test,'--quick' in sys.argv)
    print(json.dumps({'passed':len(passed),'checks':passed,'data':'synthetic only'},ensure_ascii=False))
