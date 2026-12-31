"""Independent, offline EIS diagnostics. DRT is a sensitivity check, not an assignment."""
import numpy as np
from scipy.optimize import nnls
from scipy.signal import find_peaks
from eis import predict,fit_group,window


def drt(f,z,r,mode):
    """TR-NNLS on a logarithmic grid of Debye kernels with second differences."""
    def skip(reason):
        r['drt_status']=reason
        return []
    if mode=='off':return skip('disabled')
    if len(np.unique(f))<16 or max(f)/min(f)<100:return skip('bandwidth')
    if r.get('KK_rms_pct',100)>2 or r.get('KK_max_pct',100)>5:return skip('kk')
    if np.min(z.real)<=0 or np.max(z.imag/abs(z))>.025:return skip('noncapacitive')
    if len(f)>4096:return skip('reduce_grid')
    tau=np.geomspace(.25/(2*np.pi*max(f)),4/(2*np.pi*min(f)),61)
    dt=np.log(tau[1]/tau[0])
    K=np.column_stack([np.ones(len(f)),1/(1+2j*np.pi*f[:,None]*tau)])
    scale=np.median(abs(z))
    w=scale/abs(z)/np.sqrt(len(f))
    A=np.vstack([K.real*w[:,None],K.imag*w[:,None]])
    data=np.r_[z.real*w,z.imag*w]
    penalty=np.column_stack([np.zeros(len(tau)-2),np.diff(np.eye(len(tau)),n=2,axis=0)])
    fit=[];peaks=[]
    for lam in (.0001,.001,.01):
        try:
            p,_=nnls(np.vstack([A,np.sqrt(lam)*penalty]),np.r_[data,np.zeros(len(penalty))],maxiter=900)
        except (RuntimeError,ValueError,np.linalg.LinAlgError):return skip('nnls_failed')
        fit.append(p)
        u=p[1:]/dt
        idx=find_peaks(u,prominence=max(max(u)*.06,1e-12),distance=3)[0]
        peaks.append([k for k in idx if min(f)<=1/(2*np.pi*tau[k])<=max(f)])
    stable=[k for k in peaks[1] if all(any(abs(np.log10(tau[k]/tau[j]))<=.28 for j in js) for js in (peaks[0],peaks[2]))]
    error=100*np.sqrt(np.mean(abs((K@fit[1]-z)/z)**2))
    if error>3 or fit[1][1:].sum()<scale*1e-3:stable=[]
    r.update(drt_status='screen' if stable else 'unresolved',drt_rms_pct=error,
             drt_peak_Hz=[float(1/(2*np.pi*tau[k])) for k in stable],drt_lambda=.001)
    return [dict(spectrum=r['spectrum'],tau_s=tau[k],equiv_Hz=1/(2*np.pi*tau[k]),
                 gamma_ohm_per_ln_tau=fit[1][k+1]/dt,low_lambda_gamma=fit[0][k+1]/dt,
                 high_lambda_gamma=fit[2][k+1]/dt,stable_peak=k in stable) for k in range(len(tau))]


def impedance_checks(d,gs,ids,plans,tables):
    """Reselect no circuits on held-out data. Condition on the selected topology."""
    rows=tables['eis'];train=[];tests=[]
    points={}
    for pt in tables.get('impedance',[]):
        if pt['used']:points.setdefault(pt['spectrum'],[]).append(pt)
    for r,i,c in zip(rows,ids,plans):
        f,z,used=window(d,gs[i-1],c)
        f,z=f[used],z[used]
        curves=drt(f,z,r,c['drt'])
        if curves:tables.setdefault('drt',[]).extend(curves)
        options=[p for p in tables.get('circuits',[]) if p['spectrum']==i]
        if len(options)>1:
            r['runner_up']=options[1]['model']
            r['delta_aicc']=options[1]['delta_aicc']
        r['selection']='global constraint' if c['joint'] else 'AICc' if c['model']=='auto' else 'specified'
        r['conditional_check']='insufficient'
        # Repeated frequencies remain on the same side of the split.
        frequencies,index=np.unique(f,return_inverse=True)
        hold=(index%5==2)
        if len(frequencies)<15 or 'model' not in r or len(f)>4096:
            train.append(None);tests.append(None);continue
        train.append((f[~hold],z[~hold],c))
        tests.append((f[hold],z[hold]))
    groups=[list(range(len(rows)))] if plans[0]['joint'] else [[j] for j in range(len(rows))]
    for group in groups:
        if any(train[j] is None for j in group):continue
        model=rows[group[0]]['model']
        try:
            refits,_=fit_group([train[j] for j in group],model)
        except (FloatingPointError,np.linalg.LinAlgError,ValueError,OverflowError):
            refits=[None]*len(group)
        for j,refit in zip(group,refits):
            r=rows[j]
            if refit is None:
                r['conditional_check']='failed';continue
            f,z=tests[j]
            pred=predict(f,model,refit['params'])
            predictions=dict(zip(f,pred))
            for pt in points.get(r['spectrum'],[]):
                value=predictions.get(pt['f_Hz'])
                if value is not None:
                    obs=complex(pt['Re_ohm'],pt['Im_ohm'])
                    pt.update(holdout_fit_Re=value.real,holdout_fit_Im=value.imag,
                              holdout_error_pct=100*abs((obs-value)/obs))
            rms=100*np.sqrt(np.mean(abs((z-pred)/z)**2))
            r.update(holdout_n=len(f),holdout_rms_pct=rms,conditional_check='pass' if rms<=max(1.,3*r['rms_pct']) else 'poor')
            full={v['parameter']:v for v in tables['parameters'] if v['spectrum']==r['spectrum']}
            change=max([abs(refit['params'][k]/v['value']-1) for k,v in full.items()
                        if k.startswith('R') and v['scope']!='fixed'] or [0])
            r['max_R_change_fraction']=change
            if change>.20:r['conditional_check']='unstable'
    for r in rows:
        warn=[]
        if r.get('conditional_check')!='pass':warn.append('留频复算未通过或数据不足')
        if r.get('drt_status') in ('unresolved','screen') and 'RQ-RQ' in str(r.get('model')) and len(r.get('drt_peak_Hz',[]))<2:
            warn.append('DRT 未稳定分开双弧')
        if r.get('delta_aicc',100)<2 and 'AICc' not in r['review']:warn.append('候选电路难区分')
        if warn:r['review']=' / '.join(warn+[r['review']] if not r['review'].startswith('数值筛查') else warn)
