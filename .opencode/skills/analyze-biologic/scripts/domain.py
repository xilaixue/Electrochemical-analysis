"""Conservative method detection, time-domain features and gated diffusion estimates."""
import numpy as np
from scipy.signal import find_peaks,savgol_filter
from eis import spectra
import transport

def blocks(tag):
    return [g for g in np.split(np.arange(len(tag)),np.where(tag[1:]!=tag[:-1])[0]+1) if len(g)]

def istates(a,c):
    I=a['I'];good=np.isfinite(I)
    scale=np.percentile(np.abs(I[good]),99) if good.any() else 0
    lim=c['rest_mA'] if c['rest_mA'] is not None else max(scale*.003,1e-10)
    s=np.where(abs(I)<=lim,0,np.sign(I)).astype(float)
    if 'mode' in a:s[a['mode']==3]=0
    s[~good]=9
    return s,lim

def vsteps(a,c):
    v=a.get('ctlV',a['E']);tol=c['step_mV']/1e3
    jump=np.abs(np.diff(v))>=tol
    if 'Ns' in a:jump|=np.diff(a['Ns'])!=0
    if 'ts' in a:jump|=np.diff(a['ts'])<0
    return blocks(np.r_[0,np.cumsum(jump)])

def sweeps(a):
    v=np.asarray(a.get('ctlV',a['E']))
    if np.ptp(v)<1e-6 or not np.isfinite(v).all():v=a['E']
    if len(v)<8 or not np.isfinite(v).all():return []
    w=min(11,len(v)//4*2+1)
    sm=savgol_filter(v,w,2) if w>=5 else v
    prom=max(.05*np.ptp(v),1e-5)
    turn=np.sort(np.r_[find_peaks(sm,prominence=prom,distance=4)[0],
                       find_peaks(-sm,prominence=prom,distance=4)[0]])
    ends=np.r_[0,turn,len(v)-1]
    return [np.arange(s,e+1) for s,e in zip(ends,ends[1:]) if e-s>=3]

def describe(d,c):
    a=d.a; tech=d.tech; choices=[]; why=[]; method='UNKNOWN';confidence='low'
    if 'f' in a and np.any(a['f']>0) and {'zr','zi'}<=a.keys():
        n=len(spectra(a));method='MIXED' if tech=='MB' and np.any(a['f']<=0) else 'EIS'
        confidence='high';why.append(f'有效频率与复阻抗，识别 {n} 段频扫')
        if tech=='ZIR':why.append('ZIR 属于补偿测量，不当作完整频谱');method='ZIR'
    elif tech in ('PEIS','GEIS','EIS','ZIR'):why.append('缺少频率或复阻抗，请检查导出列')
    elif 'E' in a and 't' in a:
        if tech in ('CV','CVA','LSV','OCV','PDP','GITT','PITT','HPPC'):
            method={'CVA':'CV','PDP':'LSV'}.get(tech,tech);confidence='high';why.append('仪器技术标记 '+tech)
        elif 'I' in a:
            ss,lim=istates(a,c);gs=blocks(ss)
            triplets=[g for j,g in enumerate(gs) if 0<j<len(gs)-1 and abs(ss[g[0]])==1 and len(g)>=3 and ss[gs[j-1][0]]==ss[gs[j+1][0]]==0]
            levels=vsteps(a,c); plateau=[g for g in levels if len(g)>=6 and np.ptp(a['E'][g])<max(.002,c['step_mV']*.75e-3)]
            if tech in ('CA','coV') or (tech.startswith(('ID','unknown','MB')) and len(plateau)>=3 and len(plateau)>.6*len(levels)):
                method='CA';confidence='high' if tech in ['CA','coV'] else 'medium';why.append('电位控制或稳定平台')
                if len(plateau)>=2:
                    ev=np.array([np.median(a['E'][g]) for g in plateau])
                    dec=sum(abs(a['I'][g[0]])>abs(a['I'][g[-1]])*1.3 for g in plateau)
                    if np.ptp(ev)>=c['step_mV']*1e-3 and dec>=2:
                        method='PITT';choices=['PITT','CA'];confidence='medium';why.append('多次电位阶跃，电流衰减，需确认是否滴定')
            elif tech in ('GCPL','BCD') and all(
                    any(ss[g[0]]==s and len(g)>=10 and np.ptp(a['E'][g])>.15 and
                        ('cyc' in a or np.ptp(a['t'][g])>=300) for g in gs) for s in (1,-1)):
                method='GCPL';confidence='high' if 'cyc' in a else 'medium'
                why.append('循环测试标记及双向大跨度充放电段')
                if 'cyc' not in a:why.append('缺仪器圈号，先核对循环边界和电流符号')
            elif len(triplets)>=2:
                sign={ss[g[0]] for g in triplets};dur=np.array([np.ptp(a['t'][g]) for g in triplets])
                method='GITT' if (len(sign)==1 or np.median(dur)>=60) else 'HPPC'
                choices=['GITT','HPPC','GCPL','CP'];confidence='medium';why.append(f'{len(triplets)} 组静置/电流脉冲/静置，实验目的待确认')
            elif tech in ('CP','coC','GCPL','MB','BCD','MP','CPW'):
                method={'coC':'CP','MB':'MIXED','BCD':'GCPL'}.get(tech,tech)
                confidence='high';why.append('仪器技术标记 '+tech)
            elif np.all(ss==0) and np.nanmax(abs(a['I']))<1e-8:
                method='OCV';confidence='medium';why.append('电流近零')
            else:
                scans=sweeps(a)
                if len(scans)>0 and all(abs(np.corrcoef(a['t'][g],a['E'][g])[0,1])>.997 for g in scans) and np.ptp(a['E'])>.005 and np.std(a['I'])>1e-8:
                    method='CV' if len(scans)>1 else 'LSV';confidence='medium';why.append('近线性电位扫描，按换向识别')
                    choices=['CV','LSV','CP']
                else:choices=['CA','CP','GCPL','OCV','LSV'];why.append('波形不足以唯一判定')
        elif tech in ['GCPL','CP','MB']:why.append('缺少实测电流或可换算的增量电量')
    if method=='LSV' and 'I' in a and np.nanmin(a['I'])<0<np.nanmax(a['I']):
        choices=['LSV','Tafel / 腐蚀极化'];why.append('扫描跨过零电流，若为腐蚀极化请指明阳极、阴极线性窗')
    if not why:why.append('缺关键列或未支持技术，需人工确认')
    guess=method
    if c['method']!='auto':method=c['method'];confidence='specified';why.append('已指定分析方法')
    return dict(instrument=tech,method=method,detected=guess,confidence=confidence,candidates=choices,evidence=why)

def lin(x,y):
    if len(x)<3 or not (np.all(np.isfinite(x)) and np.all(np.isfinite(y))) or np.ptp(x)<=0:return None
    dx=x-x.mean();s=float(dx@(y-y.mean())/(dx@dx));b=float(y.mean()-s*x.mean())
    fit=b+s*x;res=y-fit;rss=float(res@res);v=float((y-y.mean())@(y-y.mean()))
    return dict(slope=s,intercept=b,r2=1-rss/v if v>1e-30 else 0,
                slope_se=np.sqrt(rss/(len(x)-2)/(dx@dx)),rmse=np.sqrt(rss/len(x)),fit=fit)

def tail(t,E):
    n=min(len(t),max(3,int(np.ceil(.2*len(t)))))
    reg=lin(t[-n:],E[-n:])
    return np.median(E[-n:]),reg['slope']*60000 if reg else np.nan

def integral(t,I):
    if len(t)<2 or np.any(np.diff(t)<0) or not np.all(np.isfinite(I)):return None
    return float(np.trapezoid(I,t)/3600)

def by_id(c,i):
    return {**c,**c['segments'].get(str(i),{})}
def regress(tag,j,g,t,x,y,mask,r,pts,bad):
    ok=mask & np.isfinite(x)&np.isfinite(y)
    r['fit_n']=ok.sum()
    if ok.sum()<6:bad.append('拟合点少于 6');return
    f=lin(x[ok],y[ok])
    if not f:bad.append('拟合变量没有跨度');return
    r.update(start_s=min(t[ok]),end_s=max(t[ok]))
    fit=f.pop('fit');r.update(f)
    for k,yhat in zip(np.flatnonzero(ok),fit):
        pts.append(dict(test=tag,step=j,row=g[k]+1,t_s=t[k],x=x[k],y=y[k],predicted=yhat,residual=y[k]-yhat))
    return r['slope']

def pulses(d,c,method):
    a=d.a;T,E,I=a['t'],a['E'],a['I'];s,lim=istates(a,c);gs=blocks(s);out=[];pts=[]
    for h,g in enumerate(gs):
        if abs(s[g[0]])!=1:continue
        j=len(out)+1;cfg=by_id(c,j);bad=[]
        t=T[g]-T[g[0]];v=E[g];ii=I[g];cur=np.median(ii)
        if 'ts' in a and np.all(np.isfinite(a['ts'][g])) and 0<=a['ts'][g[0]] and a['ts'][g[0]]<max(t[-1],1)*.25 and np.allclose(np.diff(a['ts'][g]),np.diff(t),atol=.01,rtol=.01):
            t=a['ts'][g]
        tau=t[-1]
        r=dict(step=j,first=g[0]+1,last=g[-1]+1,I_mA=cur,duration_s=tau,rest_threshold_mA=lim,
               Q_mAh=integral(t,ii),E_end_V=v[-1])
        out.append(r)
        if len(g)<3 or tau<=0:bad.append('脉冲过短')
        if not np.all(np.isfinite(v)):bad.append('电位缺失')
        if abs(cur)<1e-14 or np.std(ii)>abs(cur)*.04:bad.append('脉冲电流不稳定')
        pre=gs[h-1] if h and s[gs[h-1][0]]==0 else []
        post=gs[h+1] if h+1<len(gs) and s[gs[h+1][0]]==0 else []
        if 'err' in a and np.any(a['err'][np.r_[np.asarray(pre,int),g,np.asarray(post,int)]]>0):bad.append('含仪器错误标记')
        if len(pre):
            e0,d0=tail(T[pre],E[pre]);di=cur-np.median(I[pre]);r.update(E0_V=e0,drift0_mV_min=d0,
                jump_mV=1000*(v[0]-E[pre[-1]]),gap_s=T[g[0]]-T[pre[-1]],polarization_mV=(v[-1]-e0)*1000)
            if abs(di)>1e-13:
                for sec in cfg['pulse_times_s']:
                    if t[0]<=sec<=t[-1] and len(t)>1:r[f'R_{sec:g}s_ohm']=1000*(np.interp(sec,t,v)-E[pre[-1]])/di
        else:bad.append('缺前静置')
        if len(post):
            e1,d1=tail(T[post],E[post]);r.update(E1_V=e1,drift1_mV_min=d1,relax_s=np.ptp(T[post]),
              off_jump_mV=(v[-1]-E[post[0]])*1000)
        elif method=='GITT':bad.append('缺后静置')
        if method=='GITT':
            if len(pre) and len(post):r.update(delta_Es_mV=(e1-e0)*1000)
            (lo,hi),diagnostics=transport.select_window(t,v,cfg)
            r.update(diagnostics)
            check=[]
            k=regress('GITT',j,g,t,np.sqrt(t),v,(t>=lo)&(t<=hi)&(t>0),r,pts,check)
            r['window_checks']=check
            transport.gitt(d,cfg,r,t,v,pre,post,bad,k)
            if r['route']=='finite_slab':
                fo=r['inverse']['Fo_fit']
                # Store predictions for the pulse AND open-circuit validation, not the rejected line.
                pts[:]=[pt for pt in pts if pt['step']!=j]
                dt=T[post]-T[g[-1]]
                h_on=transport.flux_step(fo*t/tau)/fo
                h_off=(transport.flux_step(fo*(1+dt/tau))-transport.flux_step(fo*dt/tau))/fo
                predictions=np.r_[e0+(e1-e0)*h_on+r['inverse']['offset_mV']/1000,e0+(e1-e0)*h_off]
                for idx,elapsed,yhat in zip(np.r_[g,post],np.r_[t,tau+dt],predictions):
                    pts.append(dict(test='GITT_finite',step=j,row=idx+1,t_s=elapsed,x=elapsed,y=E[idx],
                        predicted=yhat,residual=E[idx]-yhat))
        r['review']=' / '.join(bad) or ('表观值，复查单相假设' if method=='GITT' else '采样点与插值结果')
    return {'pulses':out,'fit_points':pts}

def pitt(d,c):
    a=d.a;T,E,I=a['t'],a['E'],a['I'];out=[];pts=[]
    groups=vsteps(a,c)
    if c['pitt_delay_s'] is not None and 'ts' in a:raise ValueError('已有工步时间，不能重复加延迟')
    for h,g in enumerate(groups):
        if 'mode' in a and np.all(a['mode'][g]==3):continue
        j=len(out)+1;cfg=by_id(c,j);bad=[];t=T[g]-T[g[0]]
        clock=False
        if 'ts' in a and np.all(np.isfinite(a['ts'][g])) and min(a['ts'][g])>=0 and np.allclose(np.diff(t),np.diff(a['ts'][g]),rtol=.01,atol=.01):
            t=a['ts'][g];clock=True
        elif cfg['pitt_delay_s'] is not None:
            t=t+cfg['pitt_delay_s'];clock=True
        v=E[g];raw=I[g];ii=raw-cfg['background_mA'];dur=t[-1]
        row=dict(step=j,first=g[0]+1,last=g[-1]+1,E_V=np.median(v),duration_s=dur,
                 I0_mA=raw[0],I_end_mA=raw[-1],Q_mAh=integral(t,raw),D_app_cm2_s=None)
        out.append(row)
        if 'err' in a and np.any(a['err'][g]>0):bad.append('含仪器错误标记')
        if h:
            row['delta_E_mV']=1000*(np.median(v)-np.median(E[groups[h-1]]))
            if abs(row['delta_E_mV'])>cfg['max_step_mV']:bad.append('电位阶跃过大')
        elif cfg['initial_V'] is not None:
            row['delta_E_mV']=1000*(np.median(v)-cfg['initial_V'])
            if abs(row['delta_E_mV'])>cfg['max_step_mV']:bad.append('首阶电位变化过大')
        else:bad.append('缺阶跃前电位')
        if abs(row.get('delta_E_mV',np.inf))<.01:bad.append('未检出电位增量')
        if not np.all(np.isfinite(ii)):bad.append('电流缺失')
        if np.any(np.diff(t)<=0):bad.append('时间不递增')
        if 'ts' in a and not clock:bad.append('工步时间异常')
        fixed_bad=bad;bad=[]
        lo,hi=cfg['pitt_window_s'] or [dur*.45,dur*.9]
        region=(t>=lo)&(t<=hi)
        mask=region&(abs(ii)>cfg['noise_mA'])
        if np.any(region&~mask):bad.append('尾段触及噪声底或缺值')
        if mask.any() and np.ptp(v[mask])>cfg['hold_tolerance_mV']/1000:bad.append('拟合段电位不稳')
        if mask.any() and np.ptp(np.sign(ii[mask]))>0:bad.append('电流变号')
        with np.errstate(divide='ignore'):y=np.log(abs(ii))
        k=regress('PITT',j,g,t,t,y,mask,row,pts,bad)
        if k is not None:
            if k>=0 or row['r2']<cfg['min_r2']:bad.append('尾段非线性或未衰减')
            elif -k*(row['end_s']-row['start_s'])<.35:bad.append('尾段动态范围不足')
            if k<0:
                row['tau_decay_s']=-1/k;row['Fo_start']=-4*k*row['start_s']/np.pi**2
                if row['Fo_start']<.2:bad.append('未进入平板长时区')
        if mask.any() and k is not None and mask.sum()>=8:
            ids=np.flatnonzero(mask)
            fits=[lin(t[s],y[s]) for s in np.array_split(ids,2)]
            if all(fits):
                row['slope_split_fraction']=abs(fits[0]['slope']-fits[1]['slope'])/max(abs(k),1e-15)
                if row['slope_split_fraction']>.20:bad.append('对数尾段斜率不稳定')
        if k is not None and mask.sum()<8:bad.append('长时尾段不足 8 点')
        if np.any(np.diff(np.sign(ii[abs(ii)>5*cfg['noise_mA']]))):fixed_bad.append('阶跃响应电流变号')
        row['window_checks']=bad.copy()
        transport.pitt_route(d,cfg,row,t,ii,v,fixed_bad,bad,k,clock)
        bad=fixed_bad
        if row['route']=='finite_slab':
            pts[:]=[pt for pt in pts if pt['step']!=j]
            x=np.flatnonzero(mask & (t>0)&(abs(ii)>5*cfg['noise_mA'])) if cfg['pitt_window_s'] else np.flatnonzero((t>0)&(abs(ii)>5*cfg['noise_mA']))
            predicted=transport.log_pitt(row['inverse']['Fo_fit']*t[x]/t[-1])+row['inverse']['offset_log_mA']
            for pos,yhat in zip(x,predicted):
                pts.append(dict(test='PITT_finite',step=j,row=g[pos]+1,t_s=t[pos],x=t[pos],y=y[pos],predicted=yhat,residual=y[pos]-yhat))
        row['review']=' / '.join(bad) or '表观值，复查界面动力学与背景'
    return {'pitt':out,'fit_points':pts}

def sign_factor(c):
    # Apply to branch selection only. Preserve currents, integrated charge and plotted data.
    return 1 if c['voltammetry_sign']=='anodic_positive' else -1

def cv(d,c):
    a=d.a;E,I,T=a['E'],a['I'],a['t'];peaks=[];branches=[];pairs=[]
    for j,g in enumerate(sweeps(a),1):
        cfg=by_id(c,j)
        if not np.isfinite(I[g]).all() or ('err' in a and np.any(a['err'][g]>0)):
            branches.append(dict(branch=j,review='含无效电流或仪器错误，请选择有效数据行'));continue
        direction=1 if E[g[-1]]>E[g[0]] else -1
        cyc=int(np.median(a['cyc'][g])) if 'cyc' in a and np.all(np.isfinite(a['cyc'][g])) else 1+(j-1)//2
        kind='up' if direction>0 else 'down'
        q=cfg['oxidation_V'] if direction>0 else cfg['reduction_V']
        mask=g if not q else g[(E[g]>=q[0])&(E[g]<=q[1])]
        span=np.ptp(T[g])
        row=dict(cycle=cyc,branch=j,direction=kind,first=g[0]+1,last=g[-1]+1,
                 scan_mV_s=1000*abs(E[g[-1]]-E[g[0]])/span if span else None,Q_mAh=integral(T[g],I[g]))
        branches.append(row)
        if len(mask)<7:row['review']='电位窗口点数不足';continue
        v=E[mask];cur=I[mask]
        if abs(v[-1]-v[0])<1e-8:row['review']='扫描电位跨度过小';continue
        nbase=max(1,min(5,len(mask)//20))
        base=np.zeros_like(cur)
        if cfg['baseline']=='linear':
            base=np.median(cur[:nbase])+(np.median(cur[-nbase:])-np.median(cur[:nbase]))*(v-v[0])/(v[-1]-v[0])
        y=(cur-base)*direction*sign_factor(cfg);w=min(cfg['smooth'],len(y) if len(y)%2 else len(y)-1)
        sm=savgol_filter(y,w,2) if w>=5 else y
        noise=np.median(abs(np.diff(y)-np.median(np.diff(y))))/.954
        prom=cfg['prominence_mA'] if cfg['prominence_mA'] is not None else max(.05*np.ptp(sm),4*noise,1e-12)
        ix,_=find_peaks(sm,prominence=prom,distance=max(2,len(sm)//80))
        valid=[]
        for point in ix:
            sub=np.arange(max(1,point-w//3),min(len(y)-1,point+w//3+1))
            if not len(sub):continue
            k=sub[np.argmax(y[sub])]
            if k in valid or y[k]<=0:continue
            valid.append(k)
            peaks.append(dict(cycle=cyc,branch=j,direction=kind,row=mask[k]+1,E_peak_V=v[k],
                voltammetry_sign=c['voltammetry_sign'],I_raw_mA=cur[k],baseline_mA=base[k],I_net_mA=cur[k]-base[k],prominence_cut_mA=prom))
        row.update(n_peaks=len(valid),review='唯一候选峰' if len(valid)==1 else '无明确峰或多峰，指定窗口后再配对')
    for cyc in sorted({p['cycle'] for p in peaks}):
        f=[p for p in peaks if p['cycle']==cyc and p['direction']=='up']
        b=[p for p in peaks if p['cycle']==cyc and p['direction']=='down']
        if len(f)==len(b)==1:
            ea,ec=f[0]['E_peak_V'],b[0]['E_peak_V']
            pairs.append(dict(cycle=cyc,Epa_V=ea,Epc_V=ec,delta_Ep_mV=(ea-ec)*1000,midpoint_V=(ea+ec)/2,
                             review='按圈次和窗口配对，需确认同一反应' if ea>ec else '峰序异常，检查电流符号、基线与配对'))
    return {'branches':branches,'peaks':peaks,'pairs':pairs}

def cottrell(d,c,groups):
    # Bard & Faulkner, 2nd ed., §5.2. A free intercept is a diagnostic for background.
    a=d.a
    rows=[];points=[]
    lo,hi=c['cottrell_window_s']
    if c['ca_delay_s'] is not None and len(groups)>1:
        raise ValueError('多阶 CA 的采样延迟可能不同，请先用 rows 取单一阶跃，或提供 step time。')
    if c['ca_delay_s'] is not None and 'ts' in a:
        raise ValueError('已有 step time，请移除 ca_delay_s 并复核仪器时间原点。')
    for j,g in enumerate(groups,1):
        r=dict(step=j,screen_pass=False)
        rows.append(r)
        if 'ts' in a:
            t=a['ts'][g]
            r['time_origin']='step time'
        elif c['ca_delay_s'] is not None:
            t=a['t'][g]-a['t'][g[0]]+c['ca_delay_s']
            r['time_origin']='confirmed delay'
        else:
            r['review']='缺 step time，请确认首个采样点相对阶跃的延迟 ca_delay_s'
            continue
        if not np.isfinite(t).all() or np.any(t<0) or np.any(np.diff(t)<=0):
            r['review']='阶跃时间缺失、重复或回退'
            continue
        use=(t>0)&(t>=lo)&(t<=hi)
        current=a['I'][g]
        bad=[]
        if np.count_nonzero(use)<6:bad.append('窗口内正时间点不足 6 个')
        if d.origin['I'].startswith('derived'):bad.append('不使用增量电量换算的电流')
        if 'err' in a and np.any(a['err'][g][use]>0):bad.append('窗口含仪器错误')
        if use.any():
            signal=current[use]
            if not np.isfinite(signal).all() or np.any(abs(signal)<=c['noise_mA']):bad.append('电流缺失或触及噪声底')
            if np.ptp(np.sign(signal))>0:bad.append('电流变号')
            if np.ptp(a['E'][g][use])>c['hold_tolerance_mV']/1000:bad.append('窗口内电位不稳')
        if not bad:
            x=np.divide(1.,np.sqrt(t),out=np.zeros_like(t),where=t>0)
            k=regress('CA',j,g,t,x,current,use,r,points,bad)
            if k is not None:
                r['slope_mA_sqrt_s']=r.pop('slope')
                r['intercept_mA']=r.pop('intercept')
                if k*np.median(current[use])<=0:bad.append('电流幅值未衰减')
                if r['r2']<c['min_r2']:bad.append('对时间平方根倒数的线性不足')
        r['screen_pass']=not bad
        r['review']=' / '.join(bad) or '仅作 Cottrell 窗口诊断，需核实背景、平面扩散、对流及反应条件'
    return dict(cottrell=rows,fit_points=points)

def basic(d,c,method):
    a=d.a;T,E=a['t'],a['E'];I=a.get('I');out=[]
    if method=='OCV' or I is None:groups=[np.arange(d.n)]
    elif method=='CA':groups=vsteps(a,c)
    elif method=='LSV':groups=sweeps(a) or [np.arange(d.n)]
    else:
        s,lim=istates(a,c);change=np.diff(s)!=0
        for key in ('Ns','mode','cyc'):
            if key in a:change|=np.diff(a[key])!=0
        if 'f' in a:change|=np.diff((a['f']>0).astype(int))!=0
        groups=blocks(np.r_[0,np.cumsum(change)])
    for j,g in enumerate(groups,1):
        tag=method
        if 'f' in a and np.all(a['f'][g]>0):continue
        if 'mode' in a and method in ('MIXED','GCPL','CP','CA'):
            tag={1:'CC',2:'CV_hold',3:'rest'}.get(a['mode'][g[0]],tag)
        t=T[g];v=E[g];e,drift=tail(t,v)
        r=dict(step=j,kind=tag,first=g[0]+1,last=g[-1]+1,duration_s=t[-1]-t[0],start_V=v[0],
               end_V=v[-1],min_V=min(v),max_V=max(v),tail_mV_min=drift)
        if 'Ns' in a:r['Ns']=a['Ns'][g[0]]
        if 'cyc' in a:r['cycle']=a['cyc'][g[0]]
        if I is not None:
            cur=I[g];r.update(mean_mA=np.mean(cur),last_mA=cur[-1],Q_mAh=integral(t,cur))
            if 'dq' in a and method in ('GCPL','MIXED','CP'):
                r.update(Q_device_mAh=np.sum(a['dq'][g]))
        if 'err' in a and np.any(a['err'][g]):r['review']='含仪器错误，禁止定量引用'
        out.append(r)
    result={'steps':out}
    if method=='CA' and c['cottrell_window_s']:
        result.update(cottrell(d,c,groups))
    if method=='LSV' and I is not None:
        taf=[]
        for key,sign in [('anodic_V',1),('cathodic_V',-1)]:
            if not c[key]:continue
            lo,hi=c[key];g=np.where((E>=lo)&(E<=hi)&(I*sign*sign_factor(c)>c['noise_mA']))[0]
            if len(g)<6 or np.any(np.diff(g)>1) or np.any(~np.isfinite(I[g])):continue
            if 'err' in a and np.any(a['err'][g]>0):continue
            x=np.log10(abs(I[g]));fit=lin(x,E[g])
            if not fit:continue
            ok=fit['slope']*sign>0 and fit['r2']>=c['min_r2'] and np.ptp(x)>=1
            taf.append(dict(branch=key,b_mV_dec=1000*fit['slope'],intercept_V=fit['intercept'],
                     r2=fit['r2'],decades=np.ptp(x),n=len(g),review='待确认活化控制' if ok else '不满足线性、方向或跨度'))
        result['tafel']=taf
    return result
