"""Model tool boundary. stdio MCP and one-shot backend share exactly the same implementation."""
import sys,os,re,json,contextlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from method_basis import VERSION
STRING={'type':'string'}
INPUT={'type':'object','additionalProperties':False,'required':['action'],'properties':{
 'action':{'type':'string','enum':['demo','analyze','revise','show','files','draft','schema'],'description':'合成演示用 demo，新文件用 analyze，追问改参数用 revise，回看用 show，查 Archive 文件用 files，仅在要求时生成待审核 draft，查参数用 schema。'},
 'sample':{'type':'string','enum':['EIS','EIS_MULTI','GITT','PITT','CV','CA','GITT_FINITE','CYCLING'],'description':'仅 demo。明确要求合成数据时生成文件并实际拟合。GITT_FINITE 为已知平板模拟，CYCLING 为三圈循环。EIS_MULTI 是同芯三谱联合拟合。EIS 自动配对 MPR 和 MPT。'},
 'source':{'type':'object','description':'仅 analyze。宿主提供的文件引用，禁止臆造。','required':['kind'],'additionalProperties':False,
           'properties':{'kind':{'type':'string','enum':['local','upload','archive']},**{k:STRING for k in ('path','reference','upload_id','reference_upload_id','cell_id','file_id')}}},
 'cell_id':{'type':'string','description':'仅真实电芯。以字符串保留前导零。'},
 'params':{'type':'object','additionalProperties':True,'description':'新任务用分析参数。重拟合只传用户改变的字段。例如 {"fmin_Hz":1,"fmax_Hz":10000,"weight":"uniform"} 或 {"segments":{"2":{"gitt_window_s":[10,60]}},"plot_segment":2}。'},
 'run_id':{'type':'string','description':'继续或回看时从本对话上次工具结果中读取，无需用户手填。'},
 'values':{'type':'object','additionalProperties':True,'description':'仅 draft。使用本次分析返回的字典字段。'}}}
TOOL={'name':'analyze','description':('处理 BioLogic 电化学分析请求。用户让你跑合成 EIS、GITT、PITT、CV 或 CA，上传 MPR / MPT 要求分析，'
    '或追问改频段、等权、换电路、重算某段、调峰窗、指定 Cottrell 时间窗或改伏安电流符号时，直接调用本工具。普通原理问答无需调用。'
    '示例 {"action":"demo","sample":"EIS"}。在当前对话回复结果，保留图片和附件。禁止自动入库。'),'inputSchema':INPUT}
import copy
item=copy.deepcopy(INPUT['properties']['source'])
source=INPUT['properties']['source']['properties']
source['kind']['enum'].append('collection')
source['items']={'type':'array','minItems':2,'maxItems':32,'items':item}
INPUT['properties']['params']['description']+=' 支持 joint、shared、initial、bounds、sample_context、prior_mode、fixed。仅用户明确确认前版固定值后单独传 confirm_fixed=true。'
TOOL['description']+=' 同电芯多温度、多 SOC、多循环跨文件用 collection。单文件多谱直接传 joint=true 和 shared。等待补充时逐项询问本人。'
INPUT['properties']['params']['description']+=' 支持 diffusion_model (auto/analytic/finite_slab)、phase_risk、kinetic_risk、pitt_delay_s、drt (auto/on/off)、cv_semiintegral、charge_sign (positive/negative)、ica_bin_mV。'
TOOL['description']+=' 支持 GITT/PITT 适用性判断、有限扩散反演、DRT、CV 半积分与循环效率、增量容量。按 decisions 解释结果边界和下一步验证。'
fields=INPUT['properties']
fields['action']['enum']+=['batch','queue']
fields['sample']['enum']+=['BATCH','INSTRUMENTS']
fields.update(items={'type':'array','minItems':1,'maxItems':128,'items':item,'description':'独立批量分析，每份单独运行，自动核对同名 MPR 与 MPT。'},
              index={'type':'integer','minimum':1,'description':'引用批次时指定要回看或重算的文件序号'},
              quick={'type':'boolean','description':'一屏摘要，原始证据与复核状态保留在结果附件中。'})
TOOL['description']+=' 多文件用 batch 和 items 独立分析，除非用户明确要求同芯联合。queue 加批次 run_id 查看待处理项，show 或 revise 加批次 run_id 和 index 指定一份。合成批量演示用 demo + BATCH，合成多仪器识别用 demo + INSTRUMENTS。'
TOOL['description']+=' 识别 BioLogic、Princeton Applied Research、Gamry、Metrohm Autolab、CH Instruments、Zahner、新威和蓝电的原始或导出文件。Princeton 原始 PAR 的未校准 EIS 只读，校准导出表需要用户确认。'
fields['params']['description']+=' confirm_calibrated_eis=true 只用于本人确认的 Princeton 已校准导出表。'
LIMIT=512000
def check(args):
    if not isinstance(args,dict) or not isinstance(args.get('action'),str):raise ValueError('缺少分析动作')
    action=args['action']
    allowed={'demo':{'sample','params'},'analyze':{'source','cell_id','params'},'revise':{'run_id','params','cell_id'},
             'files':{'cell_id'},'draft':{'run_id','values'},'show':{'run_id'},'schema':set()}
    allowed['batch']={'items','params'}
    allowed['queue']={'run_id'}
    for key in ('show','revise','demo','analyze'):allowed[key].add('quick')
    for key in ('show','revise'):allowed[key].add('index')
    if 'quick' in args and type(args['quick'])!=bool:raise ValueError('quick 应为布尔值')
    if action not in allowed or set(args)-allowed[action]-{'action'}:raise ValueError('分析动作或字段不在允许范围内')
    for k in ['params','values','source']:
        if k in args and not isinstance(args[k],dict):raise ValueError('参数应为对象')
    if action=='batch':
        items=args.get('items')
        if not isinstance(items,list) or not 1<=len(items)<=128:raise ValueError('一批需 1 至 128 个输入')
        for s in items:
            if type(s)!=dict or s.get('kind') not in ('local','upload','archive'):raise ValueError('只允许单个实测来源')
            check(dict(action='analyze',source=s))
    if action=='demo' and args.get('sample') not in fields['sample']['enum']:raise ValueError('请明确要跑哪一种合成数据，支持 EIS、EIS_MULTI、GITT、GITT_FINITE、PITT、CV、CA、CYCLING、BATCH 和 INSTRUMENTS。')
    if action=='analyze':
        source=args.get('source',{});kind=source.get('kind')
        mapping={'local':({'path'},{'reference'}),'upload':({'upload_id'},{'reference_upload_id'}),'archive':({'file_id','cell_id'},set())}
        if kind=='collection':
            items=source.get('items')
            if set(source)!={'kind','items'} or type(items)!=list or not 2<=len(items)<=32:raise ValueError('需要 2 到 32 个文件')
            for x in items:
                if type(x)!=dict or x.get('kind') not in mapping:raise ValueError('多文件引用错误')
                check({'action':'analyze','source':x})
            return action
        if kind not in mapping:raise ValueError('请附上测试文件、允许路径或 Archive 电芯和文件编号。')
        required,extra=mapping[kind]
        if set(source)-required-extra-{'kind'} or not all(source.get(k) for k in required) or not all(isinstance(v,str) for v in source.values()):raise ValueError('请核对文件来源和配对信息')
        if kind=='archive' and args.get('cell_id',source['cell_id'])!=source['cell_id']:raise ValueError('电芯编号不一致')
    if action in ['show','revise','draft','queue'] and not args.get('run_id'):raise ValueError('当前对话缺少可复用的结果，请选中要继续的那条消息。')
    if action=='files' and not args.get('cell_id'):raise ValueError('需要电芯编号')
    return action

def call(store,args):
    from reply import render,table,literal
    from analysis_engine import DEFAULT,ENUM
    action=check(args)
    import workflow,expert
    if action=='demo' and args['sample']=='INSTRUMENTS':
        from device_examples import FILES
        items=[dict(kind='synthetic',sample=k) for k in ('CV',*FILES)]
        return workflow.report(store,workflow.batch(store,items,{'inspect_only':True},demo=True))
    if action=='batch' or (action=='demo' and args['sample']=='BATCH'):
        demo=action=='demo'
        items=([dict(kind='synthetic',sample=k) for k in ('CV','GITT','GITT_FINITE','CYCLING')]
               if demo else args['items'])
        return workflow.report(store,workflow.batch(store,items,args.get('params'),demo=demo))
    if 'index' in args:args={**args,'run_id':workflow.select(store,args['run_id'],args['index'])}
    if action in ('show','queue'):
        r=store.result(args['run_id'])
        if r.get('kind')=='batch':return workflow.report(store,r,action=='queue')
        if action=='queue':raise ValueError('请提供批次编号')
    def msg(kind,text,**meta):return dict(type=kind,markdown=text,meta=meta,artifacts=[])
    if action=='schema':
        from eis import ALL,parameter_names
        return msg('schema','可用分析参数及枚举',defaults=DEFAULT,choices=ENUM,circuits={m:parameter_names(m) for m in ALL})
    if action=='files':
        files=[{k:v[k] for k in ('cell_id','file_id','name')} for v in store.db.files(args['cell_id'])]
        text=table(['电芯编号','文件编号','文件名'],[[v['cell_id'],v['file_id'],v['name']] for v in files[:20]]) if files else '当前电芯没有可用文件。'
        return msg('files',text,files=files[:50],total=len(files))
    if action=='draft':
        draft=store.draft(args['run_id'],args.get('values',{}))
        vals=draft['summary']['metadata']
        return msg('draft','草稿状态为 '+literal(draft['state'])+'，此次没有写入 Archive。\n\n'+table(['字段','待核对内容'],vals.items()),
                   draft_id=draft['draft_id'],state=draft['state'],run_id=args['run_id'],values=vals)
    binding={'cell_id':args['cell_id']} if 'cell_id' in args else {}
    if action=='show':r=store.result(args['run_id'])
    elif action=='revise':r=store.run(dict(patch=args.get('params',{}),**binding),parent=args['run_id'])
    else:
        source=dict(kind='synthetic',sample=args['sample']) if action=='demo' else args['source']
        settings=args.get('params',{})
        if action=='demo' and args['sample']=='GITT_FINITE':
            settings={**dict(method='GITT',system='insertion_half',length_um=10.,planar_confirmed=True,confirm_titration=True),**settings}
        if action=='demo' and args['sample']=='EIS_MULTI':
            settings={**dict(model='R0-RQ',joint=True,shared=['n1']),**settings}
        r=store.run(dict(source=source,settings=settings,**binding))
    prev=store.result(r['parent_id']) if r.get('parent_id') else None
    return expert.annotate(store,render(r,prev),r,args.get('quick',False))

def with_links(message,base):
    # A same-origin route implemented and protected by the host. Never expose a filesystem path.
    if not base or not message.get('artifacts'):return message
    if not re.fullmatch(r'/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+',base):raise ValueError('附件代理路径须为同源路径，不带尾斜杠')
    links=[];inline=[];files=[]
    for f in message['artifacts']:
        dest=base+'/'+message['meta']['run_id']+'/files/'+f['name']
        if f['role']=='image':inline.append('![拟合图与诊断]('+dest+')')
        else:links.append('['+f['name']+']('+dest+')')
        files.append(dict(**f,url=dest))
    return dict(message,markdown='\n\n'.join([message['markdown'],*inline,'　·　'.join(links)]).strip(),artifacts=files)

def dispatch(args):
    try:
        import main
        store=main.Store()
        return with_links(call(store,args),os.environ.get('BIOLOGIC_CHAT_ARTIFACT_BASE',''))
    except (Exception,SystemExit) as exc:
        error='分析组件尚未就绪，请在运行 OpenCode 的账户下完成离线安装。'
        if 'main' in locals():error=main.public_error(exc)
        return dict(type='error',markdown=error,meta={},artifacts=[])

def encode(data):return json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':'))
def process(req):
    if not isinstance(req,dict) or req.get('jsonrpc')!='2.0':return {'jsonrpc':'2.0','error':{'code':-32600,'message':'Invalid request'},'id':None}
    if 'id' not in req:return
    resp={'jsonrpc':'2.0','id':req['id']};m=req.get('method');p=req.get('params') or {}
    if not isinstance(p,dict):return dict(resp,error={'code':-32602,'message':'Invalid params'})
    if m=='initialize':
        v=p.get('protocolVersion')
        if v not in ('2024-11-05','2025-03-26','2025-06-18','2025-11-25'):v='2025-06-18'
        data=dict(protocolVersion=v,capabilities={'tools':{}},serverInfo={'name':'biologic','version':VERSION})
    elif m=='ping':data={}
    elif m=='tools/list':data={'tools':[TOOL]}
    elif m=='tools/call' and p.get('name')=='analyze':
        message=dispatch(p.get('arguments',{}))
        # Older OpenCode clients only preserve the text block. Keep minimal state there too.
        state={'type':message['type'],**message['meta'],'artifacts':message['artifacts']}
        text=message['markdown']+'\n\n[biologic_context] '+encode(state)
        data=dict(content=[{'type':'text','text':text}],structuredContent=message,isError=message['type']=='error')
    elif m=='tools/call':return dict(resp,error={'code':-32602,'message':'Unknown tool'})
    else:return dict(resp,error={'code':-32601,'message':'Method not found'})
    return dict(resp,result=data)

def serve():
    stream=sys.stdout.buffer
    while True:
        line=sys.stdin.buffer.readline(LIMIT+1)
        if not line:break
        try:
            if len(line)>LIMIT:
                while line and not line.endswith(b'\n'):line=sys.stdin.buffer.readline(LIMIT+1)
                raise ValueError('oversize')
            with contextlib.redirect_stdout(sys.stderr):
                resp=process(json.loads(line.decode('utf-8')))
        except (ValueError,UnicodeError):resp={'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Parse error'}}
        except Exception:resp={'jsonrpc':'2.0','id':None,'error':{'code':-32603,'message':'Internal error'}}
        if resp is not None:
            stream.write((encode(resp)+'\n').encode());stream.flush()
if __name__=='__main__':
    if len(sys.argv)==1:serve()
    elif sys.argv[1:] in (['--once'],['--tool']):
        if sys.argv[1]=='--tool':data=TOOL
        else:
            body=sys.stdin.buffer.read(LIMIT+1)
            if len(body)>LIMIT:raise SystemExit('oversize')
            with contextlib.redirect_stdout(sys.stderr):data=dispatch(json.loads(body.decode('utf-8-sig')))
        sys.stdout.buffer.write((encode(data)+'\n').encode('utf-8'))
    else:raise SystemExit('chat.py [--once | --tool]')
