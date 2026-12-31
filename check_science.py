"""Offline scientific acceptance. Includes independent finite-volume reference solutions."""
from pathlib import Path
import sys, tempfile, json
import numpy as np
from scipy.linalg import eigh_tridiagonal

ROOT=Path(__file__).resolve().parent
S=ROOT/'.opencode/skills/analyze-biologic/scripts'
sys.path.insert(0,str(S))
from analysis_engine import analyze,validate
from verify import samples,write
from electro_features import semi_integral
from eclab_io import read
from chat import TOOL

checks=[]
def ok(label,value):
    if not value:raise AssertionError(label)
    checks.append(label)

def fv(times,fo,dirichlet=False,n=256):
    """Cell-centred finite volumes on [0,1]. Constant D and insulating far face.
    Under flux control reconstruct the active surface from the first half volume.
    With surface concentration fixed, return the first face flux.
    """
    diag=np.full(n,-2.);diag[-1]=-1;diag[0]=-3 if dirichlet else -1
    rate,U=eigh_tridiagonal(diag*n*n,np.ones(n-1)*n*n)
    if dirichlet:
        return 2*n*np.exp(np.outer(times*fo,rate))@(U[0]*U.sum(axis=0))
    rate=rate[:-1]
    result=times*fo+np.expm1(np.outer(times*fo,rate))@(n*U[0,:-1]**2/rate)
    return result+np.where(times>0,.5/n,0)

cfg=dict(system='insertion_half',length_um=10.,planar_confirmed=True,confirm_titration=True)
names=['time/s','Ewe/V','I/mA']
def run(p):
    samples(p)
    def test(name,params=None,edit=None):
        path=p/name
        data=read(path)
        if edit:edit(data.a)
        res=analyze(path,params or {},dataset=data)[0]
        json.dumps(res,allow_nan=False)
        return res['tables']
    g='DEMO-02_GITT.mpt';h='DEMO-07_GITT-finite.mpt'
    def pulse(name=g,edit=None,**kw):
        return test(name,{**cfg,**kw},edit)['pulses'][0]
    def denied(**kw):
        q=pulse(**kw)
        return q.get('D_app_cm2_s') is None and q['route']=='withheld'
    q=pulse()
    ok('multi-window selection and independent relaxation',q['windows_checked']>10 and q['relax_error_fraction']<.001 and q['route']=='early_sqrt')
    ok('two endpoints stable',q['pre_tail']['slope_ok'] and q['post_tail']['slope_ok'])
    ok('known short D',abs(q['D_app_cm2_s']/5.092958e-10-1)<1e-5)
    ok('missing context',test(g)['decisions'][0]['verdict']=='withheld')
    for key,val in [('system','full_cell'),('kinetic_risk',True),('phase_risk',True),('length_um',None),
                    ('confirm_titration',False),('planar_confirmed',False),('gitt_window_s',[1,4])]:
        ok('refusal '+key,denied(**{key:val}))
    def change(col,sel,value):
        def edit(a):a[col][sel]=value
        return edit
    ok('short or zero drift is not by itself equilibrium',denied(edit=change('E',slice(181,261),3.002)))
    ok('plateau',denied(edit=change('E',slice(241,261),3.00001)))
    ok('late drift',denied(edit=change('E',slice(241,261),np.linspace(3.002,3.009,20))))
    ok('poor clock',denied(edit=change('t',90,89)))
    ok('nonconstant current',denied(edit=change('I',92,3)))
    ok('nonmonotone',denied(edit=change('E',104,3.0001)))
    def rc(a):a['E'][80:181]+=.004*(1-np.exp(-np.arange(101)/6))
    ok('fast kinetic transient',denied(edit=rc))
    def ir(a):a['E'][80:181]+=.08
    ok('dominant rapid offset',denied(edit=ir))
    ok('finite slab despite near-perfect local line',pulse(h)['r2']>.99 and pulse(h)['route']=='finite_slab')
    ok('no forced short-time assumption',denied(name=h,diffusion_model='analytic'))
    ok('manual window never silently switched',denied(name=h,gitt_window_s=[10,60]))
    ok('finite bad held-out sample',denied(name=h,edit=change('E',183,3.1)))
    t=np.arange(101);s=np.arange(1,501)
    fo=.6
    before=np.column_stack((np.arange(80),np.full(80,3.),np.zeros(80)))
    on=3.001+.005*fv(t/100,fo)/fo
    after=3+.005*(fv(1+s/100,fo)-fv(s/100,fo))/fo
    rows=np.vstack((before,np.column_stack([80+t,on,np.ones(len(t))]),np.column_stack([180+s,after,np.zeros(len(s))])))
    write(p/'fv.mpt','GITT',names,rows)
    v=pulse('fv.mpt')
    ok('independent Neumann reference',v['route']=='finite_slab' and abs(v['D_app_cm2_s']/6e-9-1)<.002)
    ok('GITT profile and holdout',v['inverse']['identifiable'] and v['inverse']['holdout_error']<.001)
    print('FV GITT',v['D_app_cm2_s'])
    fo=.37
    t=np.geomspace(.3,100,200)
    i=.04*fv(t/100,fo,True)
    rows=np.column_stack((t+10,np.full(len(t),3.01),i,t))
    write(p/'fv-pitt.mpt','PITT',names+['step time/s'],rows)
    pc={**cfg,'initial_V':3.}
    v=test('fv-pitt.mpt',pc)['pitt'][0]
    ok('independent Dirichlet reference',v['route']=='finite_slab' and abs(v['D_app_cm2_s']/3.7e-9-1)<.002)
    print('FV PITT',v['D_app_cm2_s'])
    ok('PITT no wrong asymptote',test('fv-pitt.mpt',{**pc,'diffusion_model':'analytic'})['pitt'][0]['route']=='withheld')
    ok('PITT background sign change',test('fv-pitt.mpt',pc,change('I',35,-.02))['pitt'][0]['route']=='withheld')
    write(p/'no-clock.mpt','PITT',names,rows[:,:3])
    ok('PITT needs clock for finite model',test('no-clock.mpt',{**pc,'diffusion_model':'finite_slab'})['pitt'][0]['route']=='withheld')
    ok('PITT delay supplied',test('no-clock.mpt',{**pc,'diffusion_model':'finite_slab','pitt_delay_s':.3})['pitt'][0]['route']=='finite_slab')
    no='DEMO-03_PITT.mpt'
    ok('PITT control tail',test(no,pc)['pitt'][0]['route']=='long_time')
    ok('PITT no overconfident finite inversion',test(no,{**pc,'diffusion_model':'finite_slab','pitt_delay_s':.1})['pitt'][0]['route']=='withheld')
    trial=test('DEMO-01_PEIS.mpr',dict(model='R0-RQ'))
    e=trial['eis'][0]
    ok('DRT stability matrix',len(trial['drt'])==61 and e['drt_status']=='screen' and len(e['drt_peak_Hz'])==1)
    ok('conditional prediction',e['holdout_n']>10 and e['conditional_check']=='pass')
    held=[r for r in trial['impedance'] if 'holdout_error_pct' in r]
    ok('holdout pointwise consistency',len(held)==e['holdout_n'] and
       abs(np.sqrt(np.mean([r['holdout_error_pct']**2 for r in held]))-e['holdout_rms_pct'])<1e-10)
    ok('DRT off',not test('DEMO-01_PEIS.mpr',dict(model='R0-RQ',drt='off')).get('drt'))
    bad=test('DEMO-01_PEIS.mpr',dict(model='R0-RQ'),change('zr',30,350))
    ok('noncausal outlier review',not bad.get('drt') and bad['decisions'][0]['verdict']=='review')
    little=test('DEMO-01_PEIS.mpr',dict(rows=[1,5],model='R0-RQ'))
    ok('short spectrum',little['decisions'][0]['verdict']=='withheld' and not little.get('drt'))
    cv=test('DEMO-04_CV.mpt',dict(cv_semiintegral=True))
    ok('CV unique peaks stable',len(cv['semi_integral'])>=2804 and all(b['baseline_stable'] for b in cv['branches']))
    ok('single scan rate cannot give b',not cv.get('cv_scaling'))
    ts=np.array([0,.1,.3,1.,2.6])
    ok('constant semi-integral nonuniform sampling',np.allclose(semi_integral(ts,np.full(len(ts),2.)),4*np.sqrt(ts/np.pi)))
    rows=[];time=0
    for j,rate in enumerate([.001,.002,.004,.008]):
        for sign in [1,-1]:
            for v in np.linspace(2.8,4.2,351)[::sign]:
                cur=np.sqrt(rate)*sign*np.exp(-((v-(3.5+.1*sign))/.08)**2)
                rows.append([time,v,cur,j+1]);time+=.004/rate
    write(p/'rates.mpt','CV',names+['cycle number'],rows)
    rates=test('rates.mpt')
    ok('matched scan rate exponent',len(rates.get('cv_scaling',[]))==2 and all(abs(row['b']-.5)<.01 for row in rates['cv_scaling']))
    name='DEMO-08_GCPL.mpt'
    cy=test(name);v=cy['cycles']
    ok('cycle integration',len(v)==3 and abs(v[0]['charge_mAh']-1)<1e-7 and abs(v[1]['CE_pct']-98)<1e-6)
    ok('retention baseline',abs(v[-1]['retention_pct']-98)<1e-6 and v[-1]['baseline_sequence']==1)
    ok('voltage-bin ICA signs',len(cy['ica'])>100 and all((u['branch']=='charge')==(u['dQ_dV_mAh_V']>0) for u in cy['ica']))
    ok('wrong polarity',all('retention_pct' not in x for x in test(name,dict(charge_sign='negative'))['cycles']))
    ok('truncated cycle',not test(name,dict(rows=[1,120]))['cycles'][0].get('CE_pct'))
    ok('time gap',gaptest(test,name))
    ok('terminal energy',90<v[0]['energy_efficiency_pct']<98)
    raw=np.loadtxt(p/name,skiprows=5)
    write(p/'working.mpt','GCPL',names+['cycle number'],raw)
    wk=test('working.mpt')['cycles'][0]
    ok('working potential cannot establish cell energy','energy_efficiency_pct' not in wk and abs(wk['CE_pct']-98)<1e-6)
    ok('explicit cell confirmation',test('working.mpt',{'system':'full_cell'})['cycles'][0]['energy_efficiency_pct']>90)
    bipolar=np.vstack(([0.,3.,0.],raw[:161,:3]+[3,0,0],[3650.,4.,0.],raw[161:322,:3]+[60,0,0],[7300.,3.,0.]))
    write(p/'bipolar.mpt','GCPL',names,bipolar)
    ok('large excursions with rests',test('bipolar.mpt')['cycles'][0]['origin']=='inferred')
    raw=raw[:322];raw[:,2]=np.where(raw[:,2]>0,.01,-.0098)
    raw[0,2]=raw[161,2]=0.
    write(p/'dq.mpt','GCPL',['time/s','Ecell/V','dq/mA.h','cycle number'],np.vstack(([-1,3,0,1],raw)))
    interval=test('dq.mpt')['cycles'][0]
    ok('interval dQ capacity',interval['capacity_source']=='interval_dq' and
       abs(interval['charge_mAh']-1.60)<1e-7 and abs(interval['CE_pct']-98)<1e-6)
    ok('result narrative',all(x['next_experiment'] and x['limits'] for tab in [cy,trial,cv,little] for x in tab['decisions']))
    ok('API and tool schemas',json.loads((ROOT/'examples/tool.json').read_text(encoding='utf8'))==TOOL
       and json.loads((ROOT/'openapi.json').read_text(encoding='utf8'))['components']['schemas']['ChatInput']==TOOL['inputSchema'])
    print('Passed',len(checks),'science checks')

def gaptest(test,name):
    def insert(a):a['t'][70:]+=1000
    return 'CE_pct' not in test(name,{},insert)['cycles'][0]

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:run(Path(folder))
