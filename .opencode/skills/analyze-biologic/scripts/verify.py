"""Small known-answer tests for the deployment. All generated values are synthetic."""
from pathlib import Path
import tempfile,struct,math
import numpy as np
from analysis_engine import analyze,validate
from jobs import Store,change,suggest

def write(p,tech,names,data):
    with p.open('w',encoding='utf-8',newline='') as f:
        f.write('EC-Lab ASCII FILE\nNb header lines : 5\n\n'+tech+'\n'+'\t'.join(names)+'\n')
        np.savetxt(f,np.array(data),fmt='%.13g',delimiter='\t')

def samples(path):
    path.mkdir(parents=True,exist_ok=True)
    nam=['time/s','Ewe/V','I/mA']
    f=np.logspace(5,-2,67);w=2j*np.pi*f
    z=4.2+32/(1+32*.00016*w**.88)
    Z=z*(1+.0005*np.random.default_rng(42).standard_normal(len(z)))+1j*.002*np.sin(f)
    vals=np.stack([f,Z.real,-Z.imag],axis=1).astype('<f4')
    write(path/'DEMO-01_PEIS.mpt','Potentio Electrochemical Impedance Spectroscopy',['freq/Hz','Re(Z)/Ohm','-Im(Z)/Ohm'],vals)
    def mod(name,body,ver):
        return b'MODULE'+name.ljust(10)+b'example'.ljust(25)+struct.pack('<IIII',0xffffffff,len(body),0,ver)+b'02/01/25'+body
    header=struct.pack('<IHHHH',len(f),3,32,37,38).ljust(1007,b'\0')
    (path/'DEMO-01_PEIS.mpr').write_bytes(b'BIO-LOGIC MODULAR FILE\x1a'.ljust(48)+bytes(4)+mod(b'VMP Set',bytes([29,0]),10)+mod(b'VMP data',header+vals.tobytes(),11))
    rows=[]
    for j in range(4):
        v=3.0+.002*j
        for _ in range(80):rows.append([len(rows),v,0])
        if j<3:
            for t in range(101):rows.append([len(rows),v+.003+.001*np.sqrt(t),1])
    write(path/'DEMO-02_GITT.mpt','Galvanostatic Cycling with Potential Limitation',nam,rows)
    rows=[]
    for j in range(3):
        for t in range(121):rows.append([len(rows),3.01+.01*j,.4*np.exp(-.02*t)])
    write(path/'DEMO-03_PITT.mpt','Chronoamperometry / Chronocoulometry',nam,rows)
    rows=[]
    for j in range(2):
        for sign in [1,-1]:
            for v in np.linspace(2.8,4.2,701)[::sign]:
                cur=.6*sign*np.exp(-((v-(3.5+.1*sign))/.08)**2)
                rows.append([len(rows),v,cur,j+1])
    write(path/'DEMO-04_CV.mpt','Cyclic Voltammetry',nam+['cycle number'],rows)
def example(store):
    out=store.home/'inbox'/'demo';samples(out)
    return {'note':'纯合成自检数据，不可作为实验结果。','directory':str(out),'files':[p.name for p in sorted(out.iterdir())]}
def selftest():
    passed=[]
    def expect(name,test):
        if not test:raise AssertionError(name)
        passed.append(name)
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp);s=Store(base);p=base/'inbox';samples(p)
        e=p/'DEMO-01_PEIS.mpr';ref=e.with_suffix('.mpt')
        r,_=analyze(e,{'model':'R0-RQ'},ref)
        expect('MPR / MPT signed Z',r['comparison']['status']=='PASS')
        pars={i['parameter']:i['value'] for i in r['tables']['parameters']}
        expect('CNLS R0, R1, Q, n',all(abs(pars[k]/v-1)<.01 for k,v in zip(('R0_ohm','R1_ohm','Q1_S_s^n','n1'),(4.2,32,.00016,.88))))
        expect('KK fit',r['tables']['eis'][0]['KK_rms_pct']<1.)
        wrong=p/'wrong.mpt';wrong.write_text(ref.read_text().replace('-Im(Z)','Im(Z)'),encoding='utf-8')
        expect('reject reversed sign',analyze(e,{},wrong)[0]['status']=='blocked')
        p1=p/'DEMO-02_GITT.mpt';p2=p/'DEMO-03_PITT.mpt';p3=p/'DEMO-04_CV.mpt'
        g=analyze(p1,{})[0]
        expect('GITT candidate, hold D',g['classification']['detected']=='GITT' and g['tables']['pulses'][0]['D_app_cm2_s'] is None)
        cfg={'system':'insertion_half','length_um':10,'planar_confirmed':True,'confirm_titration':True}
        g=analyze(p1,cfg)[0];q=g['tables']['pulses']
        expect('GITT three pulses',len(q)==3 and all(np.isclose(v['D_app_cm2_s'] or 0,4e-6/np.pi*(.002/.1)**2,atol=1e-16) for v in q))
        expect('No single-electrode D for full cell',analyze(p1,{**cfg,'system':'full_cell'})[0]['tables']['pulses'][0]['D_app_cm2_s'] is None)
        q=analyze(p2,{**cfg,'initial_V':3.0})[0]
        expect('PITT identified',q['classification']['method']=='PITT')
        expect('PITT tail',all(np.isclose(v['D_app_cm2_s'] or 0,.08e-6/np.pi**2,atol=1e-16) for v in q['tables']['pitt']))
        cv=analyze(p3,{})[0]
        expect('CV two peak pairs',len(cv['tables'].get('pairs',[]))==2 and all(abs(v['delta_Ep_mV']-200)<3 for v in cv['tables']['pairs']))
        r=s.run({'source':{'kind':'local','path':str(e),'reference':str(ref)},'settings':{'model':'R0-RQ'}})
        sel=suggest(s,r['run_id'],'使用 1 到 10000 Hz 等权拟合')
        rev=s.run(dict(patch=sel['patch']),parent=r['run_id'])
        expect('Revisions',rev['parent_id']==r['run_id'] and rev['settings']['weight']=='uniform' and rev['tables']['eis'][0]['excluded']>0)
        expect('Blank excluded complex components',all(all(row[k] is None for k in ('fit_Re','fit_Im','KK_Re','KK_Im')) for row in rev['tables']['impedance'] if not row['used']))
        expect('Changed fit parameter details',any(q['key']=='R1_ohm' for q in rev['changes']))
        expect('Used rows 11 to 48',rev['tables']['eis'][0]['first_used_row']==11 and rev['tables']['eis'][0]['last_used_row']==48)
        expect('Local files',all((s.folder(rev['run_id'])/f).is_file() for f in rev['artifacts']))
        expect('Write disabled',not s.draft(r['run_id'],dict(cell_id='DEMO-01',project='demo',sample_type='test'))['can_write'])
        pulse_file=p/'DEMO-05.mpt'
        data=[]
        for cur,secs in [(0,40),(-10,15),(0,40),(10,15),(0,40)]:
            for n in range(secs):data.append([len(data),3.7+cur*.004,cur])
        write(pulse_file,'Chronopotentiometry',['time/s','Ewe/V','I/mA'],data)
        h=analyze(pulse_file,{})[0]
        expect('HPPC pulse resistance',h['classification']['detected']=='HPPC' and abs(h['tables']['pulses'][0]['R_10s_ohm']-4)<1e-6)
        volts=np.linspace(-.2,.2,201);ii=np.sign(volts)*10**(abs(volts)/.10-3)
        write(pulse_file,'Linear Sweep Voltammetry',['time/s','Ewe/V','I/mA'],np.column_stack([np.arange(len(ii)),volts,ii]))
        taf=analyze(pulse_file,dict(anodic_V=[.04,.18],cathodic_V=[-.18,-.04]))[0]['tables']['tafel']
        expect('Two Tafel windows',len(taf)==2 and all(abs(abs(t['b_mV_dec'])-100)<1e-5 for t in taf))
        try:validate({'model':'invented'})
        except ValueError:passed.append('Reject unknown circuit')
        else:raise AssertionError('unrecognized circuit accepted')
    return {'passed':len(passed),'checks':passed,'data':'synthetic only'}
