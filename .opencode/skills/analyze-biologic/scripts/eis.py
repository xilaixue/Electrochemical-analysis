"""Simultaneous real/imaginary CNLS and independent linear consistency screen."""
import numpy as np
from scipy.optimize import least_squares

MODELS=['R0','R0-RC','R0-RQ','R0-RQ-RQ','R0-RQ-W','R0-RQ-RQ-W','R0-Randles','R0-RQ-Randles','R0-W']
ALL=MODELS+['L-'+x for x in MODELS]
def predict(f,model,p):
    w=2j*np.pi*f
    z=np.full_like(w,p['R0_ohm'],complex)
    if model.startswith('L-'):z+=p['L_H']*w
    k=0
    for part in model.removeprefix('L-').split('-')[1:]:
        if part=='W':z+=p['W_ohm_s-0.5']/np.sqrt(w);continue
        k+=1
        r=p[f'R{k}_ohm']
        if part=='Randles':r=r+p['W_ohm_s-0.5']/np.sqrt(w)
        y=w*p[f'C{k}_F'] if part=='RC' else p[f'Q{k}_S_s^n']*w**p[f'n{k}']
        z+=1/(1/r+y)
    return z

def linkk(f,z):
    # Complex fit of a fixed Debye basis, allowing signed coefficients.
    if len(f)<10 or max(f)/min(f)<10:return None,None
    jw=2j*np.pi*f; s=np.abs(z)
    limit=min(50,len(f)-4)
    start=min(limit,max(3,int(np.ceil(2*np.log10(max(f)/min(f))))))
    for m in range(start,limit+1):
        times=np.geomspace(1/(2*np.pi*f.max()),1/(2*np.pi*f.min()),m)
        A=np.column_stack([np.ones(len(f)),1/(1+jw[:,None]*times),jw,1/jw])
        B=A/s[:,None]; B=np.vstack([B.real,B.imag]); scale=np.linalg.norm(B,axis=0)
        q=z/s; coef=np.linalg.lstsq(B/scale,np.r_[q.real,q.imag],rcond=1e-12)[0]/scale
        R=coef[1:m+1];pos=R[R>0].sum()
        mu=1+R[R<0].sum()/max(pos,1e-20)
        if mu<.85:break
    zh=A@coef;err=abs(zh-z)/s
    return dict(M=m,mu=mu,rms_pct=100*np.sqrt(np.mean(err**2)),max_pct=100*max(err)),zh

def seed(f,z,model,variant):
    l=model.startswith('L-'); parts=model.removeprefix('L-').split('-')[1:]
    arcs=[s for s in parts if s in ('RC','RQ','Randles')]
    W=any(s in parts for s in ('W','Randles'))
    base=max(float(np.median(abs(z))),1e-9)
    span=max(float(np.ptp(z.real)),float(max(abs(z.imag))),base*.03)
    rs=max(np.min(z.real),base*.001)
    peak=np.log10(f[np.argmax(-z.imag)])
    center=np.mean(np.log10([f.min(),f.max()]))
    p={'R0_ohm':rs if variant!=2 else base*.08}
    if l:p['L_H']=max(z[f.argmax()].imag,base*.01)/(2*np.pi*f.max())
    for j,part in enumerate(arcs,1):
        R=span/len(arcs);p[f'R{j}_ohm']=R
        fr=(peak,center,center+0.7,center-0.7)[variant] if len(arcs)==1 else (
          center+(1 if j==1 else -1)*(.6,1.3,1.8,.9)[variant]+(0,.1,0,-1)[variant])
        tau=1/(2*np.pi*10**fr)
        if part=='RC':p[f'C{j}_F']=tau/R
        else:
            n=(.85,.7,.95,.8)[variant];p[f'Q{j}_S_s^n']=tau**n/R;p[f'n{j}']=n
    if W:p['W_ohm_s-0.5']=max(-z[f.argmin()].imag,base*.01)*np.sqrt(4*np.pi*min(f))
    return p

def parameter_names(model):
    return list(seed(np.array([1.,2.]),np.array([1.-1j,2.-1j]),model,0))

def limits(k):
    return (.15,1.) if k in ('n1','n2') else (1e-18,1e15)

def fit_group(entries,model):
    """Entries are (frequency, Z, settings). Each linked variable has exactly one column."""
    keys=parameter_names(model)
    shared=set(entries[0][2].get('shared',[]))
    fixed=entries[0][2].get('fixed',{})
    free={}; pairs=[]; intervals={}; starts={}
    for i,(f,z,c) in enumerate(entries):
        refs={}
        for k in keys:
            tag=(None if k in shared else i,k)
            refs[k]=tag
            lo,hi=intervals.get(tag,limits(k))
            a,b=c.get('bounds',{}).get(k,limits(k))
            lo,hi=max(lo,a),min(hi,b)
            if lo>=hi:raise ValueError('各谱的共享边界没有交集，请复核 '+k)
            intervals[tag]=(lo,hi)
            if k in fixed:
                if not lo<=fixed[k]<=hi:raise ValueError('锁定值越界，请复核 '+k)
            else:
                free.setdefault(tag,len(free))
                if k in c.get('initial',{}):starts.setdefault(tag,[]).append(c['initial'][k])
        pairs.append(refs)
    for key,values in starts.items():
        if not all(intervals[key][0]<=v<=intervals[key][1] for v in values):
            raise ValueError('初值不在共同边界内，请复核 '+key[1])
    n=2*sum(len(f) for f,z,c in entries)
    count=len(free)
    if n<=count+2:return [None]*len(entries),{}
    expmask=np.array([k.startswith('n') for _,k in free],bool)
    def encode(v):
        a=np.array(v,float);return np.where(expmask,a,np.log10(a))
    lower=encode([intervals[tag][0] for tag in free])
    upper=encode([intervals[tag][1] for tag in free])
    def unpack(x):
        vals=np.where(expmask,x,10.**x)
        return [{k:fixed[k] if k in fixed else vals[free[refs[k]]] for k in keys} for refs in pairs]
    # A single common scale keeps 'uniform' genuinely equal across spectra.
    scale=max(float(np.median(np.concatenate([abs(z) for _,z,_ in entries]))),1e-9)
    weights=[abs(z) if c['weight']=='modulus' else scale for f,z,c in entries]
    def objective(x):
        v=[]
        for (f,z,_),w,p in zip(entries,weights,unpack(x)):
            e=(predict(f,model,p)-z)/w
            v.extend([e.real,e.imag])
        return np.concatenate(v)
    if not free:
        x=np.empty(0); rss=float(np.sum(objective(x)**2))
        initial=x;cond=None;se=np.empty(0);touch=np.empty(0);rank=0
    else:
        best=None
        for variant in range(4 if 'R1_ohm' in keys else 1):
            guesses=[seed(f,z,model,variant) for f,z,c in entries]
            values=[]
            for tag in free:
                index,k=tag
                default=[p[k] for p in guesses] if index is None else [guesses[index][k]]
                vals=starts.get(tag,default) if variant==0 else default
                values.append(float(np.median(vals)) if len(vals)>1 else vals[0])
            start=np.clip(encode(values),lower,upper)
            if not variant:initial=np.where(expmask,start,10.**start)
            fit=least_squares(objective,start,bounds=(lower,upper),max_nfev=1100,xtol=1e-10,ftol=1e-10)
            if fit.success and (best is None or fit.cost<best.cost):best=fit
        if best is None:return [None]*len(entries),{}
        x=best.x;rss=2*best.cost;J=best.jac
        cond=float(np.linalg.cond(J));rank=int(np.linalg.matrix_rank(J))
        cov=np.linalg.pinv(J.T@J)*rss/(n-count)
        se=np.sqrt(np.clip(np.diag(cov),0,None))*np.where(expmask,1.,np.log(10)*10.**x)
        touch=best.active_mask
    score=n*np.log(max(rss/n,1e-24))+2*count+2*count*(count+1)/(n-count-1)
    results=[]
    for i,((f,z,c),p) in enumerate(zip(entries,unpack(x))):
        notices=[];detail={};err={}
        bad=bool(count and (rank<count or not np.isfinite(cond) or cond>1e8))
        if bad:notices.append('雅可比病态，参数不可可靠辨识')
        for k in keys:
            tag=pairs[i][k];j=free.get(tag)
            err[k]=None if bad or j is None else se[j]
            detail[k]={'scope':'fixed' if j is None else 'shared' if k in shared else 'local',
                       'initial':None if j is None else initial[j],
                       'lower':intervals[tag][0],'upper':intervals[tag][1],
                       'at_bound':bool(j is not None and touch[j])}
        if any(err[k] is not None and err[k]>.5*p[k] for k in keys):notices.append('至少一项局部相对标准误超过 50%')
        if any(item['at_bound'] for item in detail.values()):notices.append('参数触及边界')
        if not count:notices.append('全部参数固定，仅正向计算')
        peaks=[]
        for j,arc in enumerate([s for s in model.split('-') if s in ('RC','RQ','Randles')],1):
            if arc=='Randles':continue
            R=p[f'R{j}_ohm']
            tau=R*p[f'C{j}_F'] if arc=='RC' else (R*p[f'Q{j}_S_s^n'])**(1/p[f'n{j}'])
            peaks.append(1/(2*np.pi*tau))
        if len(peaks)==2 and peaks[0]<peaks[1]:
            constrained=set(c.get('initial',{}))|set(c.get('bounds',{}))|set(fixed)|shared
            if any(k.startswith(('R1','R2','Q1','Q2','n')) for k in constrained):
                notices.append('峰频顺序反转，保留受约束的原支路编号，需核对支路对应关系')
            else:
                for dic in (p,err,detail):
                    for a,b in [('R1_ohm','R2_ohm'),('Q1_S_s^n','Q2_S_s^n'),('n1','n2')]:
                        dic[a],dic[b]=dic[b],dic[a]
                peaks.reverse()
        if any(v<min(f) or v>max(f) for v in peaks):notices.append('支路峰频在测量范围外')
        if len(peaks)==2 and max(peaks)/min(peaks)<5:notices.append('支路峰频比小于 5，分解需人工复核（试用阈值）')
        zh=predict(f,model,p)
        results.append(dict(model=model,aicc=score,params=p,se=err,detail=detail,peak_Hz=peaks,condition=cond,
                            rms_pct=100*np.sqrt(np.mean(abs((zh-z)/z)**2)),flags=notices,zh=zh))
    return results,dict(model=model,n_spectra=len(entries),observations=n,free=count,fixed=len(fixed),
                        shared=sorted(shared),rank=rank,dof=n-count,condition=cond,weighted_rss=rss,aicc=score)

def one(f,z,model,weight):
    return fit_group([(f,z,{'weight':weight})],model)[0][0]

def spectra(a):
    f=a['f']; active=np.where(np.isfinite(f)&(f>0))[0]
    if not len(active):return []
    cuts=np.diff(active)>1
    for k in ('source_file','cyc','Ns','zc'):
        if k in a:cuts|=np.abs(np.diff(a[k][active]))>.5
    output=[]
    for idx in np.split(active,np.flatnonzero(cuts)+1):
        if not len(idx):continue
        d=np.diff(np.log(f[idx]));sign=np.sign(np.median(d))
        jumps=np.flatnonzero((d*sign<0)&(abs(d)>.5))+1
        output.extend(g for g in np.split(idx,jumps) if len(g))
    return output

def window(d,idx,c):
    a=d.a; f=a['f'][idx];z=a['zr'][idx]+1j*a['zi'][idx]
    ok=np.isfinite(z)&(abs(z)>0)&(f>=c['fmin_Hz'])&(f<=c['fmax_Hz'])
    if 'err' in a:ok&=a['err'][idx]==0
    for x in c['exclude_Hz']:ok&=~np.isclose(f,x,rtol=2e-5,atol=0.)
    return f,z,ok

def fit_spectrum(d,idx,c,i,joint_fit=None):
    f,z,ok=window(d,idx,c)
    row=dict(spectrum=i,row_start=idx[0]+1,row_end=idx[-1]+1,n=int(ok.sum()),excluded=int((~ok).sum()),
             channel=c['channel'],weight=c['weight'])
    if ok.any():row.update(first_used_row=idx[ok][0]+1,last_used_row=idx[ok][-1]+1)
    flags=[];pred=np.full_like(z,complex(np.nan,np.nan));kkp=np.full_like(z,complex(np.nan,np.nan))
    opts=[];params=[]
    if ok.sum()<6 or len(np.unique(f[ok]))<6:
        flags.append('有效频点不足 6 个，未拟合')
    else:
        F=f[ok];Z=z[ok];row.update(fmin_Hz=min(F),fmax_Hz=max(F))
        lin,zk=linkk(F,Z)
        if lin:
            kkp[ok]=zk;row.update(KK_rms_pct=lin['rms_pct'],KK_max_pct=lin['max_pct'],KK_mu=lin['mu'],KK_M=lin['M'])
            if lin['rms_pct']>2 or lin['max_pct']>5:flags.append('线性 KK 残差偏大，检查稳态与非线性')
            if lin['mu']>=.85:flags.append('KK 达到阶数上限，未跨过 μ 阈值')
        else:flags.append('点数或频宽不足以进行 KK 筛查')
        models=[c['model']]
        if models==['auto']:
            models=['R0','R0-RC','R0-RQ','R0-RQ-W','R0-Randles']
            if len(F)>=15:models+=['R0-RQ-RQ','R0-RQ-RQ-W']
            if Z[np.argmax(F)].imag>max(abs(Z))*.001:models+=['L-R0-RQ','L-R0-RQ-W','L-R0-RQ-RQ-W']
        fitted=[]
        for m in models:
            if joint_fit is not None:
                res=joint_fit
            else:
                try:res=fit_group([(F,Z,c)],m)[0][0]
                except (FloatingPointError,np.linalg.LinAlgError,OverflowError):res=None
            if res:fitted.append(res)
        if not fitted:flags.append('没有收敛的电路')
        else:
            fitted.sort(key=lambda x:x['aicc'])
            b=fitted[0]
            if len(fitted)>1 and fitted[1]['aicc']-b['aicc']<2:flags.append('多个电路 AICc 差小于 2')
            if b['rms_pct']>5:flags.append('相对残差偏大')
            pred[ok]=b['zh'];flags+=b['flags']
            row.update(model=b['model'],R0_ohm=b['params']['R0_ohm'],rms_pct=b['rms_pct'],aicc=b['aicc'],condition=b['condition'])
            if joint_fit is not None:
                row['aicc']=None
                row['global_aicc']=b['aicc']
            if b['model'].removeprefix('L-') in ('R0-RC','R0-RQ','R0-RQ-RQ'):
                row['Rp_ohm']=b['params']['R1_ohm']+b['params'].get('R2_ohm',0)
            # 2nd ed., Eq. 10.2.27 uses sigma*(1-j)/sqrt(omega).
            if 'W_ohm_s-0.5' in b['params']:
                row['sigma_ohm_s-0.5']=b['params']['W_ohm_s-0.5']/np.sqrt(2)
            for k,v in b['params'].items():
                params.append(dict(spectrum=i,model=b['model'],parameter=k,value=v,local_se=b['se'][k],**b['detail'][k]))
            for k,v in enumerate(b['peak_Hz']):row[f'arc{k+1}_peak_Hz']=v
            for r in ([] if joint_fit is not None else fitted):opts.append(dict(spectrum=i,model=r['model'],aicc=r['aicc'],delta_aicc=r['aicc']-b['aicc'],
                                        rms_pct=r['rms_pct'],issues=' / '.join(r['flags'])))
    row['review']=' / '.join(flags) or '数值筛查通过，归属待确认'
    pts=[]
    for j,k in enumerate(idx):
        r=(z[j]-pred[j])/max(abs(z[j]),1e-20)*100
        pts.append(dict(spectrum=i,row=k+1,f_Hz=f[j],used=bool(ok[j]),Re_ohm=z[j].real,Im_ohm=z[j].imag,
            fit_Re=pred[j].real,fit_Im=pred[j].imag,res_Re_pct=r.real,res_Im_pct=r.imag,
            KK_Re=kkp[j].real,KK_Im=kkp[j].imag))
    return row,params,opts,pts
