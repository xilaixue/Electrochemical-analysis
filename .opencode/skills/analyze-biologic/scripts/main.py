"""Executable OpenCode tool. Standard library only until local dependencies are selected."""
import sys,os
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
if os.name=='nt':
    vendor=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'BioLogicLab'/'runtime-1.0-cp311'
    if (vendor/'READY').is_file():sys.path.insert(1,str(vendor))
    else:raise SystemExit('请先运行离线包内的 install.cmd。')
for key in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):os.environ[key]='1'
os.environ['MPLBACKEND']='Agg'
import argparse,json,traceback
from devices import SUPPORTED
from jobs import Store,suggest,area
from analysis_engine import analyze,brief,obj,clean,DEFAULT,ENUM
from service import serve,public_error

def emit(value):print(json.dumps(clean(value),ensure_ascii=False,allow_nan=False,indent=2))
def report(s,r):
    q=brief(r);q['artifacts']={k:str(s.folder(r['run_id'])/k) for k in r['artifacts']}
    return q
def arguments(a):
    values=obj(a.config) if a.config else {}
    for pair in a.set:
        key,sep,text=pair.partition('=')
        if not sep:raise ValueError('请使用 --set 字段=值')
        try:values[key]=json.loads(text)
        except ValueError:values[key]=text
    return values
def main():
    parser=argparse.ArgumentParser(description='BioLogic 本机分析 / OpenCode')
    sub=parser.add_subparsers(dest='command',required=True)
    for name in ['analyze','inspect','revise','archive','batch']:
        a=sub.add_parser(name);a.add_argument('target')
        a.add_argument('--config',help='参数 JSON 文件');a.add_argument('--set',action='append',default=[])
        a.add_argument('--cell');a.add_argument('--note',default='')
        if name in ['inspect','analyze']:a.add_argument('--reference')
        if name=='archive':a.add_argument('--file-id',required=True)
    for name in ['show','files','suggest']:
        a=sub.add_parser(name);a.add_argument('target')
        if name=='suggest':a.add_argument('prompt')
    a=sub.add_parser('review');a.add_argument('target')
    a=sub.add_parser('serve');a.add_argument('--port',type=int,default=8791)
    for name in ['selftest','schema','doctor','demo']:sub.add_parser(name)
    args=parser.parse_args();cmd=args.command;s=Store()
    if cmd=='serve':return serve(args.port)
    if cmd=='schema':return emit(dict(defaults=DEFAULT,choices=ENUM))
    if cmd=='doctor':
        import numpy,scipy,openpyxl,matplotlib
        return emit(dict(python=sys.version.split()[0],platform=sys.platform,numpy=numpy.__version__,scipy=scipy.__version__,
                    matplotlib=matplotlib.__version__,openpyxl=openpyxl.__version__,home=area(),archive=s.db.enabled,write=s.db.writable))
    if cmd in ('selftest','demo'):
        from verify import selftest,example
        return emit(selftest() if cmd=='selftest' else example(s))
    if cmd=='files':return emit([{k:row[k] for k in ('cell_id','file_id','name')} for row in s.db.files(args.target)])
    if cmd=='review':
        from expert import snapshot,record,outcome
        x=args.target;r=s.result(x)
        if r.get('kind')=='batch':raise ValueError('请指定单个结果编号')
        state=snapshot(s,x);emit(dict(result=report(s,r),screen=outcome(r),review=state))
        if not sys.stdin.isatty():return
        decision=input('专家选择 accept / changes / reject，直接回车取消 > ').strip()
        if not decision:return
        reviewer=input('复核人 > ');reason=input('判定依据和修订建议 > ')
        if input('保存本地复核意见？输入 SAVE > ')!='SAVE':return
        return emit(record(s,x,reviewer=reviewer,decision=decision,reason=reason,
                           revision=state['revision'],result_hash=state['result_hash']))
    if cmd=='show':return emit(report(s,s.result(args.target)))
    if cmd=='suggest':return emit(suggest(s,args.target,args.prompt))
    params=arguments(args)
    if cmd=='inspect':return emit(analyze(args.target,params,args.reference,True)[0])
    body={'note':args.note}
    if args.cell:body['cell_id']=args.cell
    if cmd=='revise':
        body['patch']=params;return emit(report(s,s.run(body,True,args.target)))
    body['settings']=params
    if cmd=='batch':
        if args.cell:raise ValueError('批量分析不得为整目录指定同一编号')
        target=Path(args.target)
        if not target.is_dir():raise ValueError('需要单层目录路径')
        from workflow import batch
        pool=[dict(kind='local',path=str(f.resolve())) for f in sorted(target.iterdir())
              if f.is_file() and not f.is_symlink() and f.suffix.lower() in SUPPORTED]
        return emit(report(s,batch(s,pool,params,cli=True)))
    if cmd=='archive':body['source']=dict(kind='archive',cell_id=args.target,file_id=args.file_id)
    else:body['source']=dict(kind='local',path=args.target,reference=args.reference)
    emit(report(s,s.run(body,True)))
if __name__=='__main__':
    try:main()
    except Exception as exc:
        if os.environ.get('BIOLOGIC_DEBUG')=='1':traceback.print_exc()
        emit({'error':public_error(exc)});sys.exit(1)
