"""Planar Fick kernels, numerical inversion and independent eligibility checks.

The slab has one blocking face. All lengths passed to the public API are in
micrometres. No relation between sample mass and diffusion length is assumed.
"""
from __future__ import annotations
import numpy as np
from scipy.optimize import minimize_scalar

PI = np.pi
MODES = (PI * np.arange(1, 65)) ** 2
HALF_MODES = (PI * (np.arange(64) + 0.5)) ** 2


def flux_step(u):
    """Normalised surface accumulation at dimensionless time D t/L²."""
    u = np.asarray(u, float)
    v = 2 * np.sqrt(u / PI)
    late = u >= .025
    if np.any(late):
        v = np.array(v, copy=True)
        v[late] = u[late] + 1/3 - np.exp(-u[late, None]*MODES) @ (2/MODES)
    return v


def log_pitt(u):
    """Log of the planar step current up to one multiplicative constant."""
    u = np.asarray(u, float)
    early = u < .025
    out = np.empty_like(u)
    out[early] = -.5*np.log(PI*u[early])
    x = u[~early]
    out[~early] = np.log(2*np.exp(-x[:, None]*(HALF_MODES-HALF_MODES[0])).sum(axis=1))-x*HALF_MODES[0]
    return out


def regression(x,y):
    dx = x - x.mean()
    den = dx@dx
    if len(x)<3 or den<=0 or not np.isfinite(y).all():return None
    k = dx@(y-y.mean())/den
    b = y.mean()-k*x.mean()
    sse = np.sum((y-b-k*x)**2)
    r2 = 1-sse/max(np.sum((y-y.mean())**2),1e-30)
    return float(k),float(r2)


def select_window(t,v,c):
    """A long, stable interior window beats a tiny interval with very high R²."""
    x = np.sqrt(t)
    tau = t[-1]
    fixed = c['gitt_window_s']
    windows = [fixed] if fixed else [(tau*a,tau*b) for a in (.02,.05,.10,.15,.2,.3,.4)
                                      for b in (.40,.55,.65,.8,.95) if b-a>=.27]
    candidates=[]
    for lo,hi in windows:
        idx = np.flatnonzero((t>0)&(t>=lo)&(t<=hi))
        if len(idx)<8 or len(np.unique(t[idx]))<8 or np.ptp(t[idx])<.12*tau:continue
        if len(idx)>1600:idx=idx[np.linspace(0,len(idx)-1,1600).astype(int)]
        slopes=[regression(x[s],v[s]) for s in [idx,idx[:len(idx)//2],idx[len(idx)//2:]]]
        if not all(slopes):continue
        (k,r2),(kl,_),(kr,_)=slopes
        instability=abs(kl-kr)/max(abs(k),1e-15)
        good=bool(k and r2>=c['min_r2'] and instability<=.20 and kl*kr>0)
        score=r2-.12*min(instability,10)+.035*np.ptp(t[idx])/tau
        candidates.append((good,score,lo,hi,instability,k))
    if not candidates:
        return fixed or [.10*tau,.65*tau],dict(windows_checked=0,linear_window=False)
    best=max(candidates)
    k=np.array([item[-1] for item in candidates if item[0]])
    spread=(np.percentile(k,90)-np.percentile(k,10))/max(abs(best[-1]),1e-15) if len(k)>1 else None
    return best[2:4],dict(windows_checked=len(candidates),stable_windows=len(k),
                         linear_window=best[0],slope_split_fraction=best[4],
                         slope_spread_fraction=spread,manual_window=fixed is not None)


def rest_quality(t,e,threshold):
    """Test two terminal periods. A single final slope can hide oscillations."""
    if len(t)<8 or np.ptp(t)<=0 or not np.isfinite(e).all():return None
    n=max(4,int(np.ceil(len(t)*.20)))
    fit=regression(t[-n:],e[-n:])
    if fit is None:return None
    drift=fit[0]*60000
    shift=1000*abs(np.median(e[-n:])-np.median(e[-2*n:-n]))
    scatter=1000*1.4826*np.median(abs(e[-n:]-np.median(e[-n:])))
    return dict(drift_mV_min=drift,shift_mV=shift,scatter_mV=scatter,
                duration_s=float(np.ptp(t)),slope_ok=bool(abs(drift)<=threshold))


def invert(residuals,low,high):
    """Bounded 1-D profile with held-out samples, curvature and boundary checks."""
    def loss(logq,mask=True):
        r=residuals(np.exp(logq),mask)
        return float(np.mean(r*r))
    grid=np.linspace(np.log(low),np.log(high),33)
    scores=[loss(v) for v in grid]
    k=int(np.argmin(scores))
    if k in (0,len(grid)-1):return None
    fit=minimize_scalar(loss,bounds=(grid[k-1],grid[k+1]),method='bounded',options={'xatol':1e-8})
    if not fit.success:return None
    q=float(np.exp(fit.x))
    rmse=np.sqrt(fit.fun)
    hold=np.sqrt(loss(fit.x,False))
    worse=np.sqrt(min(loss(fit.x-np.log(1.5)),loss(fit.x+np.log(1.5))))
    return dict(Fo_fit=q,fit_error=rmse,holdout_error=hold,
                profile_margin=worse-rmse,identifiable=bool(worse-rmse>max(.008,.3*rmse)))


def sub(idx):
    return idx if len(idx)<=300 else idx[np.linspace(0,len(idx)-1,300,dtype=int)]


def invert_pulse(t,v,rest_t,rest_v,e0,de):
    """Fit D and a current-on voltage intercept. Equilibrium scale is measured."""
    tau=t[-1]
    ia=sub(np.flatnonzero(t>=.05*tau))
    ib=sub(np.flatnonzero((rest_t>=.015*tau)&(rest_t<=4*tau)))
    if min(len(ia),len(ib))<10 or np.ptp(rest_t[ib])<.12*tau:return None
    a=t[ia]/tau;b=rest_t[ib]/tau
    m=np.arange(len(a))%4!=1;n=np.arange(len(b))%4!=1
    y=(v[ia]-e0)/de;z=(rest_v[ib]-e0)/de
    def residuals(q,train):
        pulse=y-flux_step(q*a)/q
        pulse-=pulse[m].mean()
        relax=z-(flux_step(q*(1+b))-flux_step(q*b))/q
        return np.r_[pulse[m==train],relax[n==train]]
    fit=invert(residuals,.002,12.)
    if fit:
        q=fit['Fo_fit']
        fit['offset_mV']=1000*de*np.mean((y-flux_step(q*a)/q)[m])
        fit['holdout_n']=int((~m).sum()+(~n).sum())
        fit['error_scale']='voltage / |delta_Es|'
    return fit


def invert_step(t,i,c):
    valid=(t>0)&np.isfinite(i)&(abs(i)>max(5*c['noise_mA'],1e-18))
    if c['pitt_window_s']:
        lo,hi=c['pitt_window_s'];valid &= (t>=lo)&(t<=hi)
    ids=sub(np.flatnonzero(valid))
    if len(ids)<15 or np.ptp(np.sign(i[ids])) or np.any(np.diff(t[ids])<=0):return None
    x=t[ids]/t[-1];y=np.log(abs(i[ids]))
    mask=np.arange(len(ids))%4!=1
    def residuals(q,train):
        diff=y-log_pitt(q*x)
        return (diff-diff[mask].mean())[mask==train]
    fit=invert(residuals,.002,20.)
    if fit:
        q=fit['Fo_fit']
        fit.update(holdout_n=int((~mask).sum()),error_scale='ln |I-Ibg|',
                   offset_log_mA=np.mean((y-log_pitt(q*x))[mask]),
                   spans_transition=bool(q*x[0]<.15 and q*x[-1]>.30))
    return fit


def common(d,c,bad):
    if c['system']=='three_electrode' and d.cell_voltage_only:
        bad.append('三电极分析缺 Ewe，不能用 Ecell 推算单电极扩散系数')
    if c['system'] not in ('insertion_half','three_electrode'):bad.append('未确认单电极嵌入体系')
    if not c['planar_confirmed']:bad.append('未确认单相平板近似及几何参数')
    if not c['length_um']:bad.append('缺有效扩散长度')
    if not c['confirm_titration']:bad.append('需确认滴定协议')
    if c['phase_risk']:bad.append('已标记可能相变，单相模型不适用')
    if c['kinetic_risk']:bad.append('已标记界面动力学干扰，暂缓扩散反演')


def gitt(d,c,r,t,v,pre,post,bad,slope):
    r.update(route='withheld',D_app_cm2_s=None)
    common(d,c,bad)
    if len(pre)<1 or len(post)<1 or t[-1]<=0:return
    T,E=d.a['t'],d.a['E']
    tau=t[-1];de=r['E1_V']-r['E0_V']
    if not np.isfinite(de) or abs(de)*1000<max(c['min_dEs_mV'],1e-8):
        bad.append('准平衡变化过小，平坦区或相变风险')
        r['phase_screen']='flat_or_unresolved'
    else:r['phase_screen']='not_excluded'
    checks=[rest_quality(T[g],E[g],c['max_drift_mV_min']) for g in (pre,post)]
    r['pre_tail'],r['post_tail']=checks
    r['quasi_equilibrium']=all(z and z['slope_ok'] and z['shift_mV']<=max(.02,abs(de)*100)
                               and z['scatter_mV']<=max(.01,abs(de)*50) for z in checks)
    if not r['quasi_equilibrium']:bad.append('静置尾段漂移、波动或记录长度不足以支持准平衡')
    if np.any(np.diff(t)<=0) or not np.isfinite(t).all():bad.append('脉冲时间重复或回退')
    rest_t=T[post]-T[post[0]-1]
    if np.any(np.diff(rest_t)<=0) or rest_t[0]<0 or r['gap_s']<0:
        bad.append('静置时间重复或回退')
    if t[0]>.05*tau or r['gap_s']>.1*tau or rest_t[0]>.10*tau:
        bad.append('阶跃附近采样过疏，无法分离快速响应')
    if d.origin['I'].startswith('derived'):bad.append('电流由电量差分得到，无法验证脉冲起点')
    scale=max(abs(de),1e-12)
    if np.isfinite(v).all() and len(v)>2:
        wrong=np.diff(v)*np.sign(de)
        if np.min(wrong)<-max(.15*scale,.00025):
            bad.append('脉冲中显著反向变化，检查多过程或相变')
    if slope is not None and abs(slope)>1e-14:
        r['jump_extrap_mV']=(r['intercept']-r['E0_V'])*1000
        r['jump_to_equilibrium_ratio']=abs(r['jump_extrap_mV'])/(scale*1000)
        r['Fo_pulse']=4/PI*(de/slope)**2/tau
        r['semi_infinite_screen']=bool(r['Fo_pulse']<=c['max_Fo'])
        r['rapid_offset_gap_mV']=abs(r['jump_extrap_mV']-r['jump_mV'])
        if slope*de<=0:bad.append('斜率与准平衡变化方向矛盾')
        r['early_curvature']=bool(r['rapid_offset_gap_mV']>max(.15,scale*250))
        if r['jump_to_equilibrium_ratio']>10:bad.append('快速电压偏移远大于平衡信号，需独立校核 iR')
    if bad:return
    if slope is None or not np.isfinite(slope) or abs(slope)<=1e-14:
        bad.append('缺可辨识的脉冲斜率')
        return
    model=c['diffusion_model']
    linear=bool(r.get('linear_window') and r.get('r2',0)>=c['min_r2'] and
                (r.get('slope_spread_fraction') or 0)<=.20 and r.get('slope_se',np.inf)<.1*abs(slope))
    short=linear and r.get('semi_infinite_screen') and not r.get('early_curvature')
    if short and model!='finite_slab':
        fo=r['Fo_pulse'];route='early_sqrt'
        # A straight pulse can be followed by a relaxation incompatible with that same D.
        pick=sub(np.flatnonzero((rest_t>=.015*tau)&(rest_t<=4*tau)))
        if len(pick)<6 or np.ptp(rest_t[pick])<.12*tau:
            bad.append('缺早期静置记录，无法用弛豫独立核对脉冲斜率')
            return
        x=fo*rest_t[pick]/tau
        expected=(flux_step(x+fo)-flux_step(x))/fo
        observed=(E[post][pick]-r['E0_V'])/de
        r['relax_check_n']=len(pick)
        r['relax_error_fraction']=np.sqrt(np.mean((observed-expected)**2))
        if r['relax_error_fraction']>.10:
            bad.append('脉冲斜率无法预测弛豫，排查电荷转移、相变或切换时刻')
            return
    elif model=='analytic' or (c['gitt_window_s'] and model=='auto'):
        bad.append('指定解析窗不满足稳定线性、短时近似或快速响应筛查')
        return
    else:
        fit=invert_pulse(t,v,rest_t,E[post],r['E0_V'],de)
        r['inverse']=fit
        if not fit or not fit['identifiable'] or max(fit['fit_error'],fit['holdout_error'])>.05:
            bad.append('短时证据不足，有限平板对脉冲和弛豫联合反演无法可靠辨识')
            return
        fo=fit['Fo_fit'];route='finite_slab'
        if abs(fit['offset_mV']-r['jump_mV'])>max(.25,250*scale):
            bad.append('快速偏移随时间变化，检查电荷转移与采样延迟')
            return
        if model=='auto' and fo<=c['max_Fo']:
            bad.append('反演仍位于短时区且未得到可信线性窗，需排查界面干扰')
            return
    end=fo*rest_t[-1]/tau
    remainder=float(abs((flux_step(np.array([fo+end]))-flux_step(np.array([end])))[0]/fo-1))
    r['remaining_fraction']=remainder
    if remainder>.05:
        r['quasi_equilibrium']=False
        bad.append('按拟合时间尺度，静置结束仍可能偏离平衡超过 5%')
        return
    r.update(route=route,D_app_cm2_s=fo*(c['length_um']*1e-4)**2/tau)


def pitt_route(d,c,row,t,i,v,bad,diagnostics,k,clock):
    row.update(route='withheld',D_app_cm2_s=None)
    common(d,c,bad)
    if np.any(np.diff(t)<=0) or not np.isfinite(t).all() or t[-1]<=0:bad.append('阶跃时间无效')
    if d.origin['I'].startswith('derived'):bad.append('电流由电量差分得到')
    if bad:
        bad.extend(diagnostics)
        return
    attempt=c['diffusion_model']=='finite_slab' or (
        c['diffusion_model']=='auto' and diagnostics and not c['pitt_window_s'])
    if not attempt:
        bad.extend(diagnostics)
        if not bad and k is not None:
            row.update(route='long_time',D_app_cm2_s=-4*k*(c['length_um']*1e-4)**2/PI**2)
        return
    if not clock or np.ptp(v)>c['hold_tolerance_mV']/1000 or not np.all(np.isfinite(i)):
        bad.extend(diagnostics+['有限反演缺可靠阶跃时钟、稳定电位或实测电流'])
        return
    fit=invert_step(t,i,c);row['inverse']=fit
    if not fit or not fit['identifiable'] or not fit['spans_transition'] or max(fit['fit_error'],fit['holdout_error'])>.05:
        bad.extend(diagnostics+['有限反演缺可辨识的早晚期过渡或留出残差偏大'])
        return
    row.update(route='finite_slab',D_app_cm2_s=fit['Fo_fit']*(c['length_um']*1e-4)**2/t[-1])
