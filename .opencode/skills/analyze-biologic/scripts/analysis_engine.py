"""One engine for the OpenCode command and the intranet application."""
import json,re,math
from pathlib import Path
import numpy as np
from eclab_io import read,check,LABELS
import decisions
from impedance_review import impedance_checks
from electro_features import cv_checks,cycling
from domain import describe,pulses,pitt,cv,basic
from eis import ALL,spectra,fit_spectrum,fit_group,window
from measurement import summary
from fit_context import ADVANCED,validate_extra,build

from method_basis import VERSION,method_basis
DEFAULT=dict(confirm_calibrated_eis=False,diffusion_model='auto',phase_risk=False,kinetic_risk=False,pitt_delay_s=None,
    drt='auto',cv_semiintegral=False,charge_sign='positive',ica_bin_mV=10.,
    method='auto',system='unknown',channel='we',model='auto',weight='modulus',
    fmin_Hz=0.,fmax_Hz=1e12,exclude_Hz=[],spectra=[],rows=None,segments={},
    length_um=None,planar_confirmed=False,confirm_titration=False,rest_mA=None,
    min_r2=.98,max_drift_mV_min=.1,min_dEs_mV=.2,max_Fo=.1,gitt_window_s=None,
    pitt_window_s=None,step_mV=2.,hold_tolerance_mV=2.,max_step_mV=30.,initial_V=None,
    background_mA=0.,noise_mA=1e-8,pulse_times_s=[1,10,30],baseline='none',smooth=9,
    prominence_mA=None,oxidation_V=None,reduction_V=None,anodic_V=None,cathodic_V=None,
    chart_title='',plot_segment=None,voltammetry_sign='anodic_positive',
    cottrell_window_s=None,ca_delay_s=None,**ADVANCED)
ENUM={'diffusion_model':['auto','analytic','finite_slab'],'drt':['auto','off','on'],'charge_sign':['positive','negative'],'method':['auto','GITT','PITT','EIS','CV','LSV','CA','CP','GCPL','HPPC','OCV','MIXED'],
      'system':['unknown','insertion_half','three_electrode','full_cell','li_li','li_cu','blocking','other'],
      'voltammetry_sign':['anodic_positive','cathodic_positive'],
      'channel':['we','ce','cell'],'model':['auto']+ALL,'weight':['modulus','uniform'],'baseline':['none','linear']}
RANGES=['rows','cottrell_window_s','gitt_window_s','pitt_window_s','oxidation_V','reduction_V','anodic_V','cathodic_V']
LISTS=['exclude_Hz','spectra','pulse_times_s']
def finite(x):return type(x) in (float,int) and math.isfinite(x)
def validate(p):
    if not isinstance(p,dict):raise ValueError('参数应为 JSON 对象')
    c={**DEFAULT,**p}
    unknown=set(c)-set(DEFAULT)
    if unknown:raise ValueError('未知参数 '+', '.join(unknown))
    for k,v in c.items():
        if k in ADVANCED:validate_extra(k,v)
        elif k in ENUM:
            if v not in ENUM[k]:raise ValueError(k+' 选项不可用')
        elif k in RANGES:
            if v is None:continue
            if type(v)!=list or len(v)!=2 or not all(finite(e) for e in v) or v[0]>=v[1]:raise ValueError(k+' 应为递增区间')
            if k.endswith('_s') and v[0]<0:raise ValueError('时间窗不得为负')
            if k=='rows' and (not all(type(e)==int for e in v) or v[0]<1):raise ValueError('原始数据行从 1 起')
        elif k in LISTS:
            if type(v)!=list or len(v)>1000 or not all(finite(e) and e>0 for e in v):raise ValueError(k+' 应为正数列表')
            if k=='spectra' and any(type(e)!=int for e in v):raise ValueError('谱序号应为整数')
        elif k=='segments':
            if not isinstance(v,dict) or len(v)>500:raise ValueError('segments 无效')
            for n,u in v.items():
                if not n.isdecimal() or int(n)<1 or not isinstance(u,dict) or set(u)-{'gitt_window_s','pitt_window_s','background_mA','model','fmin_Hz','fmax_Hz','exclude_Hz','weight','oxidation_V','reduction_V','baseline','smooth','prominence_mA','initial','bounds','sample_context','profile_id','diffusion_model','phase_risk','kinetic_risk','drt'}:raise ValueError('段号或分段修改字段无效')
                validate({**c,'segments':{},**u})
        elif k in ['confirm_calibrated_eis','confirm_titration','planar_confirmed','phase_risk','kinetic_risk','cv_semiintegral']:
            if type(v)!=bool:raise ValueError(k+' 应为布尔值')
        elif k=='chart_title':
            if not isinstance(v,str) or len(v)>80 or any(ord(q)<32 for q in v):raise ValueError('请输入不超过 80 字的单行标题')
        elif k=='smooth':
            if type(v)!=int or v<1 or v>301 or not v%2:raise ValueError('smooth 仅允许 1 至 301 的奇数')
        elif k=='plot_segment':
            if v is not None and (type(v)!=int or v<1):raise ValueError('plot_segment 应为正整数')
        elif v is None and DEFAULT[k] is None:continue
        elif not finite(v) or (k not in ['initial_V','background_mA'] and v<0):raise ValueError('数值无效 '+k)
    if not .1<=c['ica_bin_mV']<=500 or not 0<c['max_Fo']<=.1:raise ValueError('请使用 0.1 至 500 mV 电压分箱，短时 Fo 阈值应在 (0, 0.1] 内')
    if c['length_um']==0 or c['fmin_Hz']>=c['fmax_Hz'] or not (0<c['min_r2']<=1) or not (0<c['max_Fo']<=1) or c['step_mV']==0:raise ValueError('请核对长度、步长、频率范围、R² 和 Fo')
    return c

def clean(o):
    if isinstance(o,np.ndarray):return clean(o.tolist())
    if isinstance(o,np.generic):return clean(o.item())
    if isinstance(o,float) and not math.isfinite(o):return None
    if isinstance(o,dict):return {k:clean(v) for k,v in o.items()}
    if isinstance(o,(tuple,list)):return [clean(v) for v in o]
    if isinstance(o,Path):return str(o)
    return o
def dump(p,value):
    p.write_text(json.dumps(clean(value),ensure_ascii=False,allow_nan=False,indent=2),encoding='utf-8')
def load(p):return Path(p).read_text(encoding='utf-8-sig')
def obj(p):return json.loads(load(p))
def shortname(n):return re.sub(r'[\x00-\x1f\\/:*?"<>|\x60#\[\]]','_',n)[:160]
def analyze(src,params=None,reference=None,inspect=False,*,dataset=None,paired=None,catalogue=None,link=None,proof=None):
    c=validate(params or {});d=dataset or read(src,c['channel'])
    validation=paired
    if reference:
        if d.path.suffix.lower()!='.mpr' or Path(reference).suffix.lower()!='.mpt':raise ValueError('配对时主文件须为 MPR，对照须为 MPT')
        validation=check(d,read(reference,c['channel']))
    offset=0
    if c['rows']:
        lo,hi=c['rows']
        if hi>d.n:raise ValueError(f'指定行超出原文件 {d.n} 个数据点')
        d=d.slice(lo-1,hi);offset=lo-1
    a=d.a;decision=describe(d,c);m=decision['method']
    result=dict(version=VERSION,name=shortname(d.path.name),sha256=d.sha,layout=d.layout,n=d.n,offset=offset,
                measurement=summary(d),columns=d.origin,classification=decision,settings=c,comparison=validation,
                notes=d.notes,tables={},status='inspected' if inspect else 'ready')
    if validation and validation['status']=='FAIL':
        result['notes'].append('同次导出对照不一致，已暂停拟合。核对是否同一文件、全行导出及单位。')
        result['status']='blocked';return clean(result),d
    device=d.meta.get('device',{})
    if device.get('block_reason'):
        result.update(status='inspected' if inspect or c['inspect_only'] else 'blocked',
                      block_reason=device['block_reason'],remedy=device['remedy'])
        d.notes.extend([device['block_reason'],device['remedy']])
        return clean(result),d
    if validation and validation['status']=='PARTIAL':d.notes.append('配对仅部分可核对，查看未覆盖列与行。')
    if 'files' in d.meta and c['rows']:raise ValueError('多文件请用谱序号选取，不能跨文件裁剪行')
    if 'f' in a and np.any(a['f']>0):
        measurement=result['measurement']
        all_scans=spectra(a)
        measurement['spectrum_count']=len(all_scans)
        if inspect or c['inspect_only']:
            from fit_context import conditions
            measurement['scans']=[]
            for i,g in enumerate(all_scans,1):
                u=c['segments'].get(str(i),{}).get('sample_context',{})
                detail=conditions(d,g,{**c,'sample_context':{**c['sample_context'],**u}},(link or {}).get('cell',{}))
                detail.update(spectrum=i,n=len(g),fmin_Hz=float(min(a['f'][g])),fmax_Hz=float(max(a['f'][g])))
                measurement['scans'].append(detail)
    if inspect or c['inspect_only']:
        result['status']='inspected'
        return clean(result),d
    pending=[i for i,item in enumerate(d.meta.get('files',[d.meta]),1)
             if item.get('device',{}).get('calibration')=='confirmation_required']
    if pending:
        if not c['confirm_calibrated_eis']:
            result.update(status='needs_input',questions=[
                '第 '+', '.join(map(str,pending))+' 份疑似 Princeton 导出表。请确认阻抗为 VersaStudio Graph View 导出的已校准值，或改交已校准表格。'])
            return clean(result),d
        d.notes.append('校准状态由用户确认，未独立验证仪器校准。')
    if (link or {}).get('status')=='conflict' and m not in ('EIS','MIXED'):
        result.update(status='needs_input',questions=['电芯编号有冲突，请先核对文件和电芯编号。'])
        return clean(result),d
    if m not in ('EIS','MIXED') and any(c[k] for k in ('initial','bounds','joint','shared','fixed','confirm_fixed','profile_id')):
        raise ValueError('电路约束只用于 EIS')
    if c['confirm_fixed'] and not c['fixed']:raise ValueError('没有待确认的固定参数')
    if d.meta.get('conflicts'):d.notes.append('警告：文件设置有冲突，需核对 '+', '.join(d.meta['conflicts']))
    if decision['confidence']=='medium':
        result['status']='review';d.notes.append('按波形推断，须复核技术与实验目的。')
    tables=result['tables']
    if c['diffusion_model']!='auto' and m not in ('GITT','PITT'):raise ValueError('扩散模型选项仅用于 GITT 或 PITT')
    if c['drt']=='on' and m not in ('EIS','MIXED'):raise ValueError('DRT 需要完整阻抗谱')
    if c['cv_semiintegral'] and m!='CV':raise ValueError('CV 半积分只在循环伏安扫描上执行')
    if c['pitt_delay_s'] is not None and m!='PITT':raise ValueError('阶跃延迟仅用于 PITT')
    if c['cottrell_window_s'] and m!='CA':
        raise ValueError('Cottrell 窗口仅用于 CA。先核实实验类型，必要时明确指定 CA。')
    if m in ('CV','LSV'):
        convention='阳极电流为正' if c['voltammetry_sign']=='anodic_positive' else '阴极电流为正'
        d.notes.append('按'+convention+'识别分支，原始电流与电量保留文件符号。')
    elif c['voltammetry_sign']!='anodic_positive':
        raise ValueError('伏安电流符号设置仅用于 CV 和 LSV。')
    if m=='EIS' and ('f' not in a or not np.any(a['f']>0)):raise ValueError('没有有效频率，不能执行 EIS')
    if m in ('EIS','MIXED') and 'f' in a and np.any(a['f']>0):
        if not {'zr','zi'}<=a.keys():raise ValueError('需复阻抗实虚部或模值和相位')
        gs=spectra(a); ids=c['spectra'] or list(range(1,len(gs)+1))
        if not ids or max(ids)>len(gs):raise ValueError(f'谱序号无效，共 {len(gs)} 谱')
        ids=list(dict.fromkeys(ids))
        if set(c['segments'])-set(map(str,ids)) and m=='EIS':raise ValueError('分谱设置包含未选谱号')
        plans,contexts,questions,token=build(d,ids,gs,c,catalogue or {},link or {},proof)
        tables['conditions']=contexts
        if token:result['fixed_proposal']=token
        if d.meta.get('identity_question'):questions.insert(0,d.meta['identity_question'])
        if questions:
            result.update(status='needs_input',questions=questions)
            return clean(result),d
        if c['fixed']:result['fixed_confirmed']=True
        simultaneous=[None]*len(ids)
        if c['joint']:
            sets=[]
            for i,settings in zip(ids,plans):
                f,z,used=window(d,gs[i-1],settings)
                if len(np.unique(f[used]))<6:raise ValueError(f'第 {i} 谱有效频点不足 6 个，未执行联合拟合')
                sets.append((f[used],z[used],settings))
            simultaneous,overall=fit_group(sets,plans[0]['model'])
            if not overall:raise ValueError('联合拟合没有收敛，请复核边界、初值和共享假设')
            tables['global_fit']=[overall]
            d.notes.append('联合求解保留每谱残差和独立参数，共享关系由用户指定。共享假设须结合温度、SOC 和循环验证。')
        for i,settings,ctx,fit in zip(ids,plans,contexts,simultaneous):
            row,pars,options,points=fit_spectrum(d,gs[i-1],settings,i,fit)
            if 'files' in d.meta:
                source=d.meta['files'][ctx['file_index']-1]
                row.update(file_index=ctx['file_index'],source_name=source['name'],
                           source_row_start=row['row_start']-source['offset'],source_row_end=row['row_end']-source['offset'])
                for pt in points:pt.update(file_index=ctx['file_index'],source_row=pt['row']-source['offset'])
            if ctx.get('issues'):d.notes.append('警告：'+ ' / '.join(ctx['issues']))
            for k,items in [('eis',[row]),('parameters',pars),('circuits',options),('impedance',points)]:tables.setdefault(k,[]).extend(items)
        impedance_checks(d,gs,ids,plans,tables)
        d.notes.append('无支路约束时按峰频降序编号。受约束的支路保留参数身份。电路不能自动归属 SEI 或电荷转移。')
        if m=='MIXED':d.notes.append('频扫已单独拟合，非频扫工步列在 steps，指定 rows 可单独重算。')
    if m not in ('EIS','ZIR','UNKNOWN'):
        if not {'t','E'}<=a.keys():
            if not tables:raise ValueError('需要时间、电位列')
        elif not np.isfinite(a['t']).all() or not np.isfinite(a['E']).all() or np.any(np.diff(a['t'])<0):
            if not tables:raise ValueError('时间回退或电位/时间缺失，请按连续行分段分析')
            d.notes.append('非连续时间域已暂停计算')
        else:
            if 'I' not in a and m not in ['OCV','MIXED']:raise ValueError('缺少实测电流或可换算的增量电量')
            if m in ('GITT','HPPC'):tables.update(pulses(d,c,m))
            elif m=='PITT':tables.update(pitt(d,c))
            elif m=='CV':tables.update(cv(d,c))
            else:tables.update(basic(d,c,m))
            if m=='CV':cv_checks(d,c,tables)
            if m=='GCPL':tables.update(cycling(d,c))
    tables={k:v for k,v in tables.items() if v}
    if offset:
        for items in tables.values():
            for r in items:
                for key in ('row','row_start','row_end','first','last','first_used_row','last_used_row'):
                    if key in r:r[key]+=offset
    result['tables']=tables
    if tables:
        basis=method_basis(m, 'eis' in tables)
        if basis:result['method_basis']=basis
    if not tables:
        result.update(status='review');d.notes.append('未做定量拟合。请确认方法、数据行及列。')
    if m in ('PITT','GITT') and not any(r.get('D_app_cm2_s') for r in tables.get('pitt',tables.get('pulses',[]))):
        result.update(status='review');d.notes.append('未签发扩散系数，原因见分段 review。请勿用默认几何长度填补。')
    if m in ('EIS','MIXED') and tables.get('eis') and any('model' not in r or not r['review'].startswith('数值筛查') for r in tables['eis']):result['status']='review'
    if any(not item.get('screen_pass') for item in tables.get('cottrell',[])):result['status']='review'
    if any(item['delta_Ep_mV']<=0 for item in tables.get('pairs',[])):result['status']='review'
    if any(not item['review'].startswith('待确认') for item in tables.get('tafel',[])):result['status']='review'
    if m=='CV' and (not tables.get('peaks') or any(r.get('n_peaks')!=1 for r in tables.get('branches',[]))):result['status']='review'
    if m in ('PITT','GITT') and any(v.get('D_app_cm2_s') is None for v in tables.get('pitt',tables.get('pulses',[]))):result['status']='review'
    if m=='LSV' and (c['anodic_V'] or c['cathodic_V']) and len(tables.get('tafel',[]))<sum(bool(c[k]) for k in ('anodic_V','cathodic_V')):
        result['status']='review';d.notes.append('至少一个 Tafel 窗口缺少连续的同号点，未输出该支斜率。')
    if validation and validation['status']=='PARTIAL':result['status']='review'
    if any('错误' in n or '警告' in n for n in d.notes):result['status']='review'
    if c['segments']:
        used={str(r[k]) for name in ['eis','pulses','pitt','branches'] for r in tables.get(name,[]) for k in ('spectrum','step','branch') if k in r}
        if set(c['segments'])-used:raise ValueError('指定的分段编号在本次选择范围内不存在')
    if c['plot_segment'] and not any(r.get('spectrum',r.get('step',r.get('branch')))==c['plot_segment'] for name in ['eis','pulses','pitt','branches','steps'] for r in tables.get(name,[])):raise ValueError('所选绘图段不存在')
    tables['decisions']=decisions.describe(m,tables)
    if any(q['verdict'] in ('review','withheld') for q in tables['decisions']):result['status']='review'
    return clean(result),d

def brief(r,limit=8):
    q={k:v for k,v in r.items() if k not in ('tables','columns','settings')}
    q['table_counts']={k:len(v) for k,v in r['tables'].items()}
    q['tables']={k:v[:limit] for k,v in r['tables'].items() if k not in ('fit_points','impedance','drt','ica','semi_integral')}
    return q
