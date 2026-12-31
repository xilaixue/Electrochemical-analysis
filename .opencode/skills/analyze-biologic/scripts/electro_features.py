"""Branch-resolved CV and interval-resolved cycling diagnostics."""
from __future__ import annotations
import numpy as np
from scipy.signal import find_peaks,savgol_filter


def semi_integral(t,i):
    """Left-history convolution of a piecewise constant interval-mean current."""
    if len(t)>3000 or np.any(np.diff(t)<=0):return None
    out=np.zeros(len(t));mid=(i[1:]+i[:-1])/2
    for j in range(1,len(t)):
        kernel=np.sqrt(np.maximum(t[j]-t[:j+1],0.))
        out[j]=-2/np.sqrt(np.pi)*(mid[:j]@np.diff(kernel))
    return out


def cv_checks(d,c,tables):
    e,t,i=(d.a[k] for k in ('E','t','I'))
    semi=[];candidates={'up':[],'down':[]}
    for b in tables['branches']:
        if not b.get('scan_mV_s'):continue
        j=b['branch'];direction=b['direction']
        cfg={**c,**c['segments'].get(str(j),{})}
        a=b['first']-1;z=b['last'];v=e[a:z];time=t[a:z];raw=i[a:z]
        if len(v)<7:continue
        sign=(1 if direction=='up' else -1)*(1 if c['voltammetry_sign']=='anodic_positive' else -1)
        bounds=cfg['oxidation_V' if direction=='up' else 'reduction_V']
        base=np.linspace(float(np.median(raw[:3])),float(np.median(raw[-3:])),len(raw))
        width=min(9,len(raw)-1 if len(raw)%2==0 else len(raw))
        alt=sign*(raw-base if cfg['baseline']=='none' else raw)
        smooth=savgol_filter(alt,width,2)
        prom=max(.06*np.ptp(smooth),1e-12)
        secondary=find_peaks(smooth,prominence=prom,distance=max(2,len(smooth)//80))[0]
        secondary=[n for n in secondary if smooth[n]>0 and (not bounds or bounds[0]<=v[n]<=bounds[1])]
        b['alternate_peak_count']=len(secondary)
        b['scan_linear_r2']=float(np.corrcoef(time,v)[0,1]**2) if np.ptp(v)>0 and np.ptp(time)>0 else 0
        b['baseline_stable']=False
        peaks=[p for p in tables.get('peaks',[]) if p['branch']==j]
        if len(secondary)==len(peaks)==1:
            p=peaks[0]
            displacement=abs(v[secondary[0]]-p['E_peak_V'])*1e3
            b['alternate_shift_mV']=displacement
            b['baseline_stable']=bool(displacement<=max(5.,3000*np.median(abs(np.diff(v)))))
            if b['baseline_stable'] and b['scan_linear_r2']>.995:
                candidates[direction].append((b['scan_mV_s'],abs(p['I_net_mA']),p['E_peak_V'],cfg['baseline']))
        if cfg['cv_semiintegral']:
            y=semi_integral(time,raw-base if cfg['baseline']=='linear' else raw)
            if y is None:b['semi_integral']='requires distinct times, at most 3000 samples per branch'
            else:
                b['semi_integral']='reset at branch start'
                semi.extend(dict(branch=j,row=a+n+1,E_V=v[n],I_semi_mA_sqrt_s=w) for n,w in enumerate(y))
    if semi:tables['semi_integral']=semi
    for direction,x in candidates.items():
        if len(x)<3 or len({p[3] for p in x})>1:continue
        v,y,ep=np.array([p[:3] for p in x]).T
        if min(v)<=0 or min(y)<=0 or len(np.unique(np.round(np.log10(v),2)))<3 or max(v)/min(v)<3 or np.ptp(ep)>.075:continue
        slope,intercept=np.polyfit(np.log(v),np.log(y),1)
        err=np.log(y)-(slope*np.log(v)+intercept)
        den=np.sum((np.log(y)-np.log(y).mean())**2)
        r2=1-err@err/den if den>1e-15 else 0.
        tables.setdefault('cv_scaling',[]).append(dict(direction=direction,n=len(x),b=slope,r2=r2,
            scan_min_mV_s=min(v),scan_max_mV_s=max(v),review='需核对相同反应与循环历史，幂律只描述样本内趋势'))


def cycling(d,c):
    a=d.a;t=a['t'];e=a['E'];i=a['I']*(1 if c['charge_sign']=='positive' else -1)
    if len(t)<3:return {}
    derived=d.origin['I'].startswith('derived')
    if derived and not np.isfinite(i[0]) and a['dq'][0]==0:i[0]=0.
    cell=a.get('Ecell',e if c['system']=='full_cell' else None)
    if cell is None:d.notes.append('缺独立电芯电压或全电池确认，未计算电芯能量及能量效率。')
    if derived:d.notes.append('循环容量使用已记录的分段增量电量。换向时刻不作跨段插值。')
    threshold=max(1e-10,float(c['rest_mA'] or 0))
    state=np.where(abs(i)<=threshold,0,np.sign(i))
    if 'mode' in a:state[a['mode']==3]=0
    if 'cyc' in a and np.isfinite(a['cyc']).all():
        cyc=a['cyc'];source='instrument'
    else:
        cyc=np.ones(len(i));j=1;seen=False
        for n,kind in enumerate(state):
            if kind<0:seen=True
            if kind>0 and seen:j+=1;seen=False
            cyc[n]=j
        source='inferred'
    splits=np.flatnonzero(np.diff(cyc)!=0)+1
    result=[];ica=[];ref=None
    for seq,g in enumerate(np.split(np.arange(len(i)),splits),1):
        if not len(g):continue
        code=float(cyc[g[0]])
        r=dict(sequence=seq,cycle=code,origin=source,first=g[0]+1,last=g[-1]+1)
        result.append(r)
        r['capacity_source']='interval_dq' if derived else 'trapezoid'
        good_cell=cell is not None and np.isfinite(cell[g]).all() and np.all(cell[g]>=0)
        issues=[]
        if 'err' in a and np.any(a['err'][g]):issues.append('含仪器错误')
        if np.any(np.diff(t[g])<0) or not np.isfinite(i[g]).all() or not np.isfinite(e[g]).all():issues.append('无效时间、电压或电流')
        if len(g)<4:issues.append('采样不足')
        if issues:r['review']=' / '.join(issues);continue
        # Do not bridge a rest, reversal or cycle boundary with a trapezoid.
        states=state[g];runs=np.split(g,np.flatnonzero(np.diff(states)!=0)+1)
        active=[b for b in runs if len(b)>1 and state[b[0]]!=0]
        if any(len(b)==1 and state[b[0]]!=0 for b in runs):issues.append('存在单点电流段')
        tags=[state[b[0]] for b in active]
        if not tags or 1 not in tags or -1 not in tags:issues.append('缺完整充放电对')
        elif tags[0]<0 or np.any(np.diff(tags)>0):issues.append('圈内顺序不符合先充后放')
        if np.any(np.diff(t[g])==0):issues.append('重复时间需核实')
        for sign,label in [(1,'charge'),(-1,'discharge')]:
            parts=[b for b in active if state[b[0]]==sign]
            if not parts:continue
            q=energy=0.
            for b in parts:
                dt=np.diff(t[b]);mag=abs(i[b]);vol=e[b]
                dq=abs(a['dq'][b[1:]]) if derived else dt*(mag[:-1]+mag[1:])/7200
                # dq[k] describes the preceding interval. Never integrate a mean current twice.
                q+=float(np.sum(abs(a['dq'][b])) if derived else np.sum(dq))
                if good_cell:
                    voltage=cell[b]
                    if derived:energy+=float(np.sum(abs(a['dq'][b])*voltage))
                    else:energy+=float(np.sum(dt*(mag[:-1]*voltage[:-1]+mag[1:]*voltage[1:])/7200))
                if len(dt)>4 and max(dt)>10*np.median(dt):issues.append('采样间隔突变')
                # ICA only on well-sampled monotone, effectively constant-current runs.
                dv=c['ica_bin_mV']*.001
                axis=sign*vol
                if (len(b)<15 or np.std(mag)>.04*np.mean(mag) or np.min(np.diff(axis))<=0 or
                    np.ptp(axis)<6*dv or np.max(np.diff(axis))>2*dv or min(dt)<=0):continue
                if np.ptp(axis)/dv>20000:continue
                grid=np.arange(axis[0],axis[-1],dv)
                if len(grid)<6 or len(grid)>20000:continue
                Q=np.interp(grid,axis,np.r_[0.,np.cumsum(dq)])
                ica.extend(dict(sequence=seq,cycle=code,branch=label,first=b[0]+1,E_V=sign*x,
                                dQ_dV_mAh_V=sign*y) for x,y in zip((grid[:-1]+grid[1:])/2,np.diff(Q)/dv))
            r[label+'_mAh']=q
            if good_cell:r[label+'_mWh']=energy
        if not issues and min(r.get(k,0) for k in ('charge_mAh','discharge_mAh'))>0:
            r['CE_pct']=100*r['discharge_mAh']/r['charge_mAh']
            if good_cell and r['charge_mWh']>0:
                r['energy_efficiency_pct']=100*r['discharge_mWh']/r['charge_mWh']
            if r['CE_pct']>101:issues.append('库仑效率偏高，复核圈界')
            if not issues:
                if ref is None:ref=(seq,r['discharge_mAh'])
                r['baseline_sequence']=ref[0];r['retention_pct']=100*r['discharge_mAh']/ref[1]
        elif not issues:issues.append('容量积分不完整')
        r['review']=' / '.join(dict.fromkeys(issues)) if issues else '已积分，需核对截止条件'
        if issues:
            while ica and ica[-1]['sequence']==seq:ica.pop()
    return {'cycles':result,'ica':ica}
