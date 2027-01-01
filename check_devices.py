"""Instrument routing, calibration gates, cross-format known answers and optional public fixtures."""
import sys,tempfile,argparse,io,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'.opencode/skills/analyze-biologic/scripts'))
from agent_bridge import Conversation
from eclab_io import read
from analysis_engine import analyze
from collection_io import combine
from device_examples import write,FILES
from devices import BIO,PAR,GAM,AUTO,CHI,ZAH,NEW,LAND,UNKNOWN
from openpyxl import Workbook
import numpy as np
passed=[]
def check(label,condition):
    if not condition:raise AssertionError(label)
    passed.append(label)
def refuse(label,fn):
    try:fn()
    except ValueError:passed.append(label);return
    raise AssertionError(label)
def test(work):
    paths={k:work/v for k,v in FILES.items()}
    for k,p in paths.items():write(p,k)
    data={k:read(p) for k,p in paths.items()}
    thread=Conversation(work/'chat','/agent/results')
    msg=thread.demo('跑一组合成多仪器识别')
    items=msg['meta']['items']
    check('eight families',[v['vendor'] for v in items]==[BIO,PAR,GAM,AUTO,CHI,ZAH,NEW,LAND])
    check('recognized models',[v['model'] for v in items]==[None,'VersaSTAT4','REF3000','PGSTAT302N','CHI660E',None,'CT-4008T','CT2001A'])
    check('methods',[v['method'] for v in items]==['CV','EIS','EIS','EIS','CV','EIS','GCPL','GCPL'])
    check('demo is inspection',all(v['grade']=='inventory' or v['index']==2 for v in items))
    check('review queue highlights calibration',msg['meta']['pending']==[2] and 'Graph View' in msg['markdown'])
    check('no data substitution',thread.demo('跑一组合成多仪器识别',has_files=True) is None)
    for k in ('PRINCETON','GAMRY','ZAHNER','AUTOLAB'):
        a=data[k].a;z=2+15/(1+2j*np.pi*a['f']*.01)
        check(k+' signed complex',len(z)==57 and np.allclose(a['zr']+1j*a['zi'],z,rtol=1e-11))
    for key in ('t','E','I','cyc','Ns'):
        check('BTS / LAND '+key,np.allclose(data['NEWARE'].a[key],data['LAND'].a[key]))
    check('full cell only',all(data[k].cell_voltage_only for k in ('NEWARE','LAND')))
    check('CV ampere conversion',np.isclose(data['CHI'].a['I'].max(),.4,rtol=.003))
    par=paths['PRINCETON'];raw=par.read_bytes()
    for patch in ({},{'method':'EIS','confirm_calibrated_eis':True},{'method':'CV','rows':[1,30]}):
        r,_=analyze(par,patch)
        check('direct PAR refused',r['status']=='blocked' and not r['tables'] and 'Graph View' in r['remedy'])
    refuse('joint raw PAR refused',lambda:combine([dict(source=paths[k],name=k) for k in ('GAMRY','PRINCETON')],'we'))
    def file(name,content):
        p=work/name;p.write_bytes(content if isinstance(content,bytes) else content.encode('utf-8'));return p
    check('renamed PAR',analyze(file('misleading.csv',raw))[0]['status']=='blocked')
    msg=thread.analyze_attachments([('raw.par',raw)])
    check('chat reports PAR restriction',msg['meta']['status']=='blocked' and 'Graph View' in msg['markdown'])
    check('PAR time',read(file('pulse.par',raw.replace(b'Frequency(Hz)',b'Other'))).meta['device']['capability']=='read')
    bare=paths['AUTOLAB'].read_text().split('\n',1)[1]
    header='Instrument: Princeton Applied Research PARSTAT 4000\n'
    exp=(header+bare).encode()
    first=thread.analyze_attachments([('calibrated.csv',exp)])
    check('export requires user confirmation',first['meta']['status']=='needs_input')
    second=thread.tool(dict(action='revise',params={'confirm_calibrated_eis':True,'model':'R0-RC'}),reply_to=first['meta']['run_id'])
    fit=thread.store.result(second['meta']['run_id'])
    check('confirmed graph export R0',np.isclose(fit['tables']['eis'][0]['R0_ohm'],2,rtol=1e-5))
    check('metadata explicitly uncalibrated',analyze(file('original.txt',header+'Uncalibrated\n'+bare),{'confirm_calibrated_eis':True})[0]['status']=='blocked')
    comb,_=combine([dict(source=p,name=p.name) for p in (paths['GAMRY'],file('graph.csv',exp))],'we')
    check('collection retains calibration gate',analyze(paths['GAMRY'],dataset=comb)[0]['status']=='needs_input')
    g=paths['GAMRY'].read_bytes()
    check('aborted DTA',analyze(file('abort.dta',g+b'EXPERIMENTABORTED\tBOOL\tT\n'))[0]['status']=='blocked')
    check('serial suffix excluded','123456' not in str(read(file('serial.dta',g.replace(b'REF3000',b'REF3000-123456'))).meta))
    check('unknown manufacturer',read(file('Gamry.csv','Sample: VersaSTAT4\nCell: CHI660E\n'+bare)).meta['device']['vendor']==UNKNOWN)
    refuse('conflicting vendors',lambda:read(file('conflict.csv',header+'Instrument: Neware\n'+bare)))
    refuse('duplicate channel',lambda:read(file('two.csv','Time/s,Potential/V,Potential/mV\n0,1,1000')))
    refuse('conflicting signs',lambda:read(file('sign.csv','f/Hz,Zre/ohm,Zim/ohm,-Zim/ohm\n1,1,2,2')))
    refuse('units required',lambda:read(file('bad.csv','time,potential,current\n1,2,3')))
    refuse('no clock as voltage',lambda:read(file('bad2.csv','time/s,potential/V\n1,12:00:01')))
    refuse('insufficient time units',lambda:read(file('numeric.csv','Total Time,Voltage/V\n10,1')))
    refuse('clock going backwards',lambda:read(file('reset.csv','Total Time,Voltage/V\n00:00:05,3\n00:00:01,2')))
    refuse('truncated ISM',lambda:read(file('short.ism',paths['ZAHNER'].read_bytes()[:150])))
    test=read(file('units.csv',"Frequency/mHz;Zre/mΩ;Zim/mΩ\n40;2,25;-2,5"))
    check('milli and decimal comma',np.allclose([test.a[k][0] for k in ('f','zr','zi')],[.04,.00225,-.0025]))
    check('MHz',read(file('f.csv','Frequency/MHz,Zre/ohm,Zim/ohm\n2,1,-2')).a['f'][0]==2e6)
    book=Workbook();book.active.title='设备信息';book.active.append(['设备型号','蓝电 CT2001A'])
    sh=book.create_sheet('逐点数据');sh.append(['循环号','工步号','总时间','电压(V)','电流(μA)']);sh.append([1,2,'01:00:10',4.2,2000])
    x=work/'data.xlsx';book.save(x)
    d=read(x)
    check('Chinese XLSX',d.meta['device']['vendor']==LAND and d.a['I'][0]==2 and d.a['t'][0]==3610)
    book.copy_worksheet(sh);book.save(x);book.close()
    refuse('two XLSX channels',lambda:read(x))
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for v in ('testinfo.xml','step.xml','data.ndc'):z.writestr(v,b'')
    for name,b in [('raw.ndax',buf.getvalue()),('raw.nda',b'NEWARE2021sample')]:
        a=thread.analyze_attachments([(name,b)])
        check('identify only '+name,a['meta']['device']['vendor']==NEW and a['meta']['status']=='blocked')
    for ext,hint in [('cld',LAND),('nox',AUTO),('bin',CHI),('ndax',NEW),('ism',ZAH)]:
        v=read(file('guess.'+ext,b'unknown')).meta['device']
        check('extension hint '+ext,v['candidate']==hint and v['vendor']==UNKNOWN and v['capability']=='identify_only')
    mixed=thread.analyze_attachments([('empty.csv',b''),('bad.xyz',b'?'),('cycle.tsv',paths['LAND'].read_bytes()),('raw.par',raw)])
    rows=thread.store.result(mixed['meta']['run_id'])['tables']['batch']
    check('independent staging',[v['grade'] for v in rows[:2]]==['error','error'] and rows[2]['method']=='GCPL' and rows[3]['grade']=='stop')
    a=thread.store.result(rows[2]['run_id'])
    check('cycling known CE',np.isclose(a['tables']['cycles'][0]['CE_pct'],98,atol=.1))
def public(base):
    imp=base/'imp/data'
    cases=[('BioLogic.mpt',BIO,'SP-150',43,-.38998979),('CHInstruments.txt',CHI,'CHI660E',73,-2.748),
           ('Gamry.DTA',GAM,'REF3000',72,-1367.239),('VersaStudio.par',PAR,'VersaSTAT4',61,4.575431),
           ('Autolab.txt',UNKNOWN,None,41,.007191946),('Parstat.txt',UNKNOWN,None,812,0.)]
    for suffix,v,m,n,zi in cases:
        f=imp/('exampleData'+suffix);d=read(f);q=d.meta['device']
        check('public '+suffix,d.n==n and (q['vendor'],q['model'])==(v,m) and np.isclose(d.a['zi'][0],zi))
    for suffix in ('GamryABORT.DTA','VersaStudio.par'):
        check('public block '+suffix,analyze(imp/('exampleData'+suffix))[0]['status']=='blocked')
    check('PAR candidate only',analyze(imp/'exampleDataParstat.txt')[0]['status']=='needs_input')
    d=read(base/'za/Examples/EditImpedanceData/li-ion-battery.ism')
    check('public ISM',d.n==128 and np.isclose(d.a['zi'][0],-.53585019) and d.meta['device']['vendor']==ZAH)
    for rel in ('Issue72/TestFile.nda','Issue60/BTS85-36-6-5-110-20240424.ndax'):
        d=read(base/'neware/tests/nda/github'/rel)
        check('public '+rel,d.n==0 and d.meta['device']['vendor']==NEW)
    for suffix in ('Powersuite.txt','ZPlot.z','.csv'):
        refuse('unsupported layout '+suffix,lambda:read(imp/('exampleData'+suffix)))
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--public',type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:test(Path(folder))
    print('Passed',len(passed),'generated device checks')
    if args.public:
        before=len(passed);public(args.public);print('Passed',len(passed)-before,'public fixture checks')
