"""Small known-answer tests for the deployment. All generated values are synthetic."""
from pathlib import Path
import tempfile,struct,math
import numpy as np
from analysis_engine import analyze,validate
from jobs import Store,change,suggest
from eclab_io import read, check as compare_measurements
from eis import predict

def write(p,tech,names,data):
    with p.open('w',encoding='utf-8',newline='') as f:
        f.write('EC-Lab ASCII FILE\nNb header lines : 5\n\n'+tech+'\n'+'\t'.join(names)+'\n')
        np.savetxt(f,np.array(data),fmt='%.13g',delimiter='\t')

def samples(path):
    path.mkdir(parents=True,exist_ok=True)
    multi_sample(path)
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
    rows=[[float(j),3.,0.] for j in range(80)]
    # Exact constant-flux diffusion series, sampled through the return to equilibrium.
    modes=(np.arange(1,180)*np.pi)**2
    def step(u):return u+1/3-2*np.sum(np.exp(-modes*u)/modes) if u else 0.
    Fo=4/np.pi*(.002/.1)**2*100
    for j in range(3):
        v=3.0+.002*j;start=rows[-1][0]+1
        for t in range(101):rows.append([start+t,v+.003+.002*step(Fo*t/100)/Fo,1])
        for dt in np.r_[np.linspace(1,150,40),np.linspace(200,6500,40)]:
            rows.append([start+100+dt,v+.002*(step(Fo*(1+dt/100))-step(Fo*dt/100))/Fo,0])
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
    elapsed=np.arange(1,202)*.1
    # A known diffusion-like transient plus a small, constant background (mA).
    write(path/'DEMO-05_CA.mpt','Chronoamperometry',nam+['step time/s'],
          np.column_stack([elapsed+2,np.full_like(elapsed,3.3),.12/np.sqrt(elapsed)+.005,elapsed]))

    rows=[[float(j),3.,0.] for j in range(80)]
    fo=.8
    for t in range(101):rows.append([80+t,3.001+.005*step(fo*t/100)/fo,1])
    for s in range(1,501):rows.append([180+s,3+.005*(step(fo*(1+s/100))-step(fo*s/100))/fo,0])
    write(path/'DEMO-07_GITT-finite.mpt','GITT',nam,rows)
    rows=[]
    for j in range(3):
        for sign in [1,-1]:
            start=rows[-1][0]+1 if rows else 0.
            for x in np.linspace(0,1,161):
                f=x if sign>0 else 1-x
                rows.append([start+3600*x*(1-.01*j)*(1 if sign>0 else .98),
                             3.1+.8*f+.05*np.tanh((f-.5)*7)+.04*sign,sign,j+1])
    write(path/'DEMO-08_GCPL.mpt','Galvanostatic Cycling with Potential Limitation',
          ['time/s','Ecell/V','I/mA','cycle number'],rows)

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
        # Theoretical limits and source provenance, independent of peak/circuit optimizers.
        from method_basis import VERSION
        expect('method-specific references',all('Wiley (2001)' in x['method_basis']['textbook'] and
               sec in x['method_basis']['sections'] and x['version']==VERSION
               for x,sec in ((r,'10.1'),(g,'8.1'),(q,'5.2'),(cv,'6.5'))))
        expect('separate titration references','1.2133112' in g['method_basis']['supplemental'][0]['url']
               and 'AN70' in q['method_basis']['supplemental'][0]['label'])
        freq=1/(2*np.pi*100*.0002)
        rc=predict(np.array([freq]),'R0-RC',dict(R0_ohm=2,R1_ohm=100,C1_F=.0002))
        expect('ideal RC at corner frequency',abs(rc[0]-(52-50j))<1e-10)
        zw=predict(np.array([1/(2*np.pi)]),'R0-W',{'R0_ohm':0,'W_ohm_s-0.5':np.sqrt(2)})
        expect('Warburg coefficient and sign',abs(zw[0]-(1-1j))<1e-12)
        # Series Ru and Cd during a potential sweep, initially equilibrated (Bard & Faulkner, 2nd ed. Eq. 1.2.15).
        # Exact exponential response for each branch with continuity across reversal.
        cap=p/'ideal_cap.mpt';ru=2500.;cd=20e-6;speed=.15;period=1.
        t=np.linspace(0.,2*period,2001);turn=cd*speed*(1-np.exp(-period/(ru*cd)))
        volts=speed*np.minimum(t,2*period-t)
        cur=np.where(t<=period,cd*speed*(1-np.exp(-t/(ru*cd))),
                     -cd*speed+(turn+cd*speed)*np.exp(-(t-period)/(ru*cd)))
        write(cap,'Cyclic Voltammetry',['time/s','Ewe/V','I/A'],np.column_stack([t,volts,cur]))
        cap_result,cap_data=analyze(cap,{})
        expect('pure charging does not imply a peak pair',not cap_result['tables'].get('pairs')
               and cap_result['status']=='review' and len(cap_result['tables']['branches'])==2)
        expect('charging plateau A to mA',abs(cap_data.a['I'][1000]-.003)<1e-10)
        expect('charging time constant',abs(cap_data.a['I'][50]-.003*(1-np.exp(-1)))<1e-12)
        # Ecell must not be silently interpreted as Ewe in a three-electrode analysis.
        three={**cfg,'system':'three_electrode','initial_V':3.0}
        for src,label,table in [(p1,'Ecell/V','pulses'),(p2,'Ewe-Ece/V','pitt')]:
            cell=p/('cell-'+src.name)
            cell.write_text(src.read_text(encoding='utf-8').replace('Ewe/V',label),encoding='utf-8')
            cr,cdat=analyze(cell,three)
            expect(label+' does not license electrode D',cr['status']=='review' and len(cr['tables'][table])==3
                   and all(x['D_app_cm2_s'] is None and 'Ewe' in x['review'] for x in cr['tables'][table]))
            expect(label+' vs Ewe channel mismatch',compare_measurements(read(src),cdat)['status']=='FAIL')
            expect(label+' same-channel check',compare_measurements(cdat,read(cell))['status']=='PASS')
        both=p/'both.mpt'
        rows=np.loadtxt(p1,skiprows=5)
        write(both,'GITT',['time/s','Ecell/V','Ewe/V','I/mA'],
              np.column_stack([rows[:,0],rows[:,1]+.2,rows[:,1],rows[:,2]]))
        tr,td=analyze(both,three)
        expect('working electrode when both columns exist',not td.cell_voltage_only and
               abs(tr['tables']['pulses'][0]['E0_V']-3)<1e-9 and tr['tables']['pulses'][0]['D_app_cm2_s'] is not None)
        expect('GITT length scaling',np.isclose(analyze(p1,{**cfg,'length_um':20})[0]['tables']['pulses'][0]['D_app_cm2_s'],
               4*g['tables']['pulses'][0]['D_app_cm2_s'],atol=1e-17))
        expect('PITT natural log decay',abs(q['tables']['pitt'][0]['tau_decay_s']-50)<1e-8)
        early=analyze(p2,{**three,'pitt_window_s':[0,20]})[0]['tables']['pitt']
        expect('PITT early window held',all(x['D_app_cm2_s'] is None and '长时' in x['review'] for x in early))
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
        # Opposite signs are sometimes used in textbooks and acquisition programs.
        reverse={'voltammetry_sign':'cathodic_positive'}
        write(pulse_file,'Linear Sweep Voltammetry',['time/s','Ewe/V','I/mA'],np.column_stack([np.arange(len(ii)),volts,-ii]))
        ta2=analyze(pulse_file,{**reverse,'anodic_V':[.04,.18],'cathodic_V':[-.18,-.04]})[0]['tables']['tafel']
        expect('Tafel sign convention',ta2==taf)
        data=np.loadtxt(p3,skiprows=5);data[:,2]*=-1
        write(pulse_file,'Cyclic Voltammetry',['time/s','Ewe/V','I/mA','cycle number'],data)
        inv,raw=analyze(pulse_file,reverse)
        expect('CV same peaks with reversed input sign',inv['tables']['pairs']==cv['tables']['pairs'])
        expect('CV keeps raw polarity',inv['tables']['peaks'][0]['I_raw_mA']==-cv['tables']['peaks'][0]['I_raw_mA']
               and np.array_equal(raw.a['I'],data[:,2]))
        # The real and imaginary components each carry sigma/sqrt(omega).
        freq=np.logspace(-2,3,32);wt=2*np.pi*freq
        write(pulse_file,'PEIS',['freq/Hz','Re(Z)/Ohm','-Im(Z)/Ohm'],
              np.column_stack([freq,3+6/np.sqrt(wt),6/np.sqrt(wt)]))
        ew=analyze(pulse_file,{'model':'R0-W'})[0]['tables']
        expect('Warburg two conventions',abs(ew['eis'][0]['sigma_ohm_s-0.5']-6)<1e-7
               and len(ew['parameters'])==2 and abs(ew['parameters'][1]['value']-6*np.sqrt(2))<1e-7)
        ca=p/'DEMO-05_CA.mpt';window={'cottrell_window_s':[1.,10.]}
        def diagnostic(path,**kw):return analyze(path,{**window,**kw})[0]['tables']['cottrell'][0]
        expect('CA default summary only','cottrell' not in analyze(ca)[0]['tables'])
        fit=diagnostic(ca)
        expect('Cottrell known slope and background',fit['screen_pass'] and fit['fit_n']==91
               and abs(fit['slope_mA_sqrt_s']-.12)<1e-10 and abs(fit['intercept_mA']-.005)<1e-10)
        cadata=np.loadtxt(ca,skiprows=5)
        write(pulse_file,'CA',['time/s','Ewe/V','I/mA'],cadata[:,:3])
        expect('CA unconfirmed timing held',not diagnostic(pulse_file)['screen_pass'])
        fit=diagnostic(pulse_file,ca_delay_s=.1)
        expect('CA explicit time origin',abs(fit['slope_mA_sqrt_s']-.12)<1e-10)
        cadata[30,2]*=-1
        write(pulse_file,'CA',['time/s','Ewe/V','I/mA','step time/s'],cadata)
        expect('CA reversal held',not diagnostic(pulse_file)['screen_pass'])
        for label,path,config in [('CA duplicate timing',ca,{**window,'ca_delay_s':.1}),
                                  ('CA window not PITT',p2,window)]:
            try:analyze(path,config)
            except ValueError:passed.append(label)
            else:raise AssertionError(label)
        try:validate({'model':'invented'})
        except ValueError:passed.append('Reject unknown circuit')
        else:raise AssertionError('unrecognized circuit accepted')
    return {'passed':len(passed),'checks':passed,'data':'synthetic only'}


def multi_sample(path,cell='DEMO-06',scans=(0,1,2),filename='DEMO-06_PEIS'):
    """Synthetic PEIS with one exponent shared across nonidentical frequency grids."""
    root=path/filename
    def module(name,body,version):
        return b'MODULE'+name.ljust(10)+b'example'.ljust(25)+struct.pack('<IIII',0xffffffff,len(body),0,version)+b'02/01/25'+body
    settings=bytearray(640);settings[0]=29
    for i,text in [(7,f'cell_id={cell}; cathode=POS-A; anode=NEG-B'),(286,'POS-A'),(448,'EL-DEMO')]:
        raw=text.encode();settings[i]=len(raw);settings[i+1:i+1+len(raw)]=raw
    log=bytearray(960);struct.pack_into('<d',log,585,45689.5)
    columns=(32,37,38,206,24,6,4,33)
    record=struct.Struct('<ffffdfdf')
    rows=[]
    for j in scans:
        f=np.logspace(4,-1,51+2*j)
        r0=[.008,.006,.005][j];r1=[.024,.016,.010][j]
        z=r0+r1/(1+r1*0.14*(2j*np.pi*f)**.86)
        rng=np.random.default_rng(713+j)
        z+=abs(z)*.0007*(rng.normal(size=len(f))+1j*rng.normal(size=len(f)))
        for hz,w in zip(f,z):rows.append(record.pack(hz,w.real,-w.imag,[5,25,45][j],j+1,3.4+j*.2,len(rows)*2,.005))
    head=struct.pack('<IH'+'H'*len(columns),len(rows),len(columns),*columns).ljust(1007,b'\0')
    root.with_suffix('.mpr').write_bytes(b'BIO-LOGIC MODULAR FILE\x1a'.ljust(48)+bytes(4)+module(b'VMP Set',settings,10)+module(b'VMP data',head+b''.join(rows),11)+module(b'VMP LOG',log,10))
    write(root.with_suffix('.mpt'),'Potentio Electrochemical Impedance Spectroscopy',
          ['freq/Hz','Re(Z)/Ohm','-Im(Z)/Ohm','Temperature/°C','cycle number','Ewe/V','time/s','|Ewe|/V'],
          [record.unpack(row) for row in rows])
