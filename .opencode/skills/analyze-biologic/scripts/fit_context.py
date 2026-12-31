"""Resolve conditions and constrained EIS plans before entering the optimiser."""
import json,math,hashlib,unicodedata
from eis import parameter_names,limits,ALL
from measurement import summary

PARAMS=set().union(*(parameter_names(m) for m in ALL))
CONTEXT=('electrolyte','cathode','anode','temperature_C','soc_pct','cycle')
ADVANCED=dict(initial={},bounds={},fixed={},confirm_fixed=False,shared=[],joint=False,
              inspect_only=False,prior_mode='auto',sample_context={},profile_id='',same_cell=False)
def number(x):
    return type(x) in (float,int) and math.isfinite(x)
def valid_param(k,n):
    if k not in PARAMS or not number(n):return False
    lo,hi=limits(k)
    return lo<=n<=hi
def validate_extra(k,v):
    if k in ('initial','bounds','fixed'):
        if type(v)!=dict:raise ValueError(k+' 应为参数对象')
        for key,x in v.items():
            if key not in PARAMS:raise ValueError('未知电路参数 '+str(key))
            if k=='bounds':
                if type(x)!=list or len(x)!=2 or not all(valid_param(key,a) for a in x) or x[0]>=x[1]:
                    raise ValueError('需要有效递增边界 '+key)
            elif not (k=='fixed' and x is None) and not valid_param(key,x):
                raise ValueError('参数数值或单位无效 '+key)
    elif k=='shared':
        if not isinstance(v,list) or not all(isinstance(x,str) and x in PARAMS for x in v) or len(v)!=len(set(v)):
            raise ValueError('共享参数名错误或重复')
    elif k in ('confirm_fixed','joint','same_cell','inspect_only'):
        if type(v)!=bool:raise ValueError('开关应为布尔值 '+k)
    elif k=='prior_mode':
        if v not in ('auto','required','off'):raise ValueError('prior_mode 无效')
    elif k=='profile_id':
        if type(v)!=str or len(v)>96:raise ValueError('字典条目编号无效')
    elif k=='sample_context':
        if not isinstance(v,dict) or set(v)-set(CONTEXT):raise ValueError('样品条件字段无效')
        for key,val in v.items():
            if key in CONTEXT[:3]:
                if not isinstance(val,str) or not val.strip() or len(val)>150 or not val.isprintable():raise ValueError('请填写有效的 '+key)
            elif not number(val) or not {'temperature_C':-273.15<val<1000,'soc_pct':0<=val<=100,'cycle':val>=0 and int(val)==val}[key]:
                raise ValueError('测试条件无效 '+key)
def normal(s):return unicodedata.normalize('NFKC',str(s)).strip()
def conditions(d,g,c,cell):
    part=int(d.a['source_file'][g[0]])-1 if 'source_file' in d.a else 0
    meta=d.meta['files'][part] if 'files' in d.meta else d.meta
    raw=meta.get('values',{})
    out={'file_index':part+1};origin={};issues=[]
    stats=summary(d,g)['measured']
    for k in CONTEXT:
        offered=c['sample_context'].get(k)
        recorded=raw.get(k)
        db=cell.get(k)
        if k=='temperature_C' and db is not None:
            try:db=float(db)
            except (TypeError,ValueError):db=None
            if db is not None and not number(db):db=None
        if k in ('temperature_C','cycle') and k in stats:
            s=stats[k];v=s['median']
            out[k]=v;out[k+'_range']=[s['min'],s['max']];origin[k]='measured'
            if offered is not None and not s['min']<=offered<=s['max']:
                issues.append(k+' 与实测列有冲突，按实测范围匹配')
            continue
        if offered is not None:
            out[k]=offered;origin[k]='user'
        elif k in meta.get('conflicts',[]):
            issues.append(k+' 文件内冲突，请确认')
        elif recorded is not None and db is not None and normal(recorded)!=normal(db) and (k!='temperature_C' or float(recorded)!=float(db)):
            issues.append(k+' 文件与电芯记录不一致，请确认')
        elif recorded is not None:
            out[k]=recorded;origin[k]='file'
        elif db is not None and (number(db) or isinstance(db,str) and db.strip()):
            out[k]=db;origin[k]='archive'
    out['origin']=origin
    if issues:out['issues']=issues
    return out

def choose(c,ctx,profiles):
    subset=[]
    for p in profiles:
        if not isinstance(p,dict) or p.get('approved') is not True:continue
        if c['profile_id'] and c['profile_id']!=p.get('id'):continue
        if p.get('channel')!=c['channel'] or p.get('system',c['system'])!=c['system']:continue
        if c['model']!='auto' and p.get('model')!=c['model']:continue
        if not all(isinstance(p.get(k),str) and p[k].strip() and normal(ctx.get(k,''))==normal(p[k]) for k in CONTEXT[:3]):continue
        t=ctx.get('temperature_C_range',[ctx.get('temperature_C')]*2)
        temp=p.get('temperature_C')
        if not (type(temp)==list and len(temp)==2 and all(number(x) for x in temp+t) and temp[0]<=t[0]<=t[1]<=temp[1]):continue
        compatible=True
        for key in ('soc_pct','cycle'):
            if key not in p:continue
            interval=p[key];actual=ctx.get(key+'_range',[ctx.get(key)]*2)
            if not (type(interval)==list and len(interval)==2 and all(number(x) for x in interval+actual) and interval[0]<=actual[0]<=actual[1]<=interval[1]):
                compatible=False
        if not compatible:continue
        if p.get('model') not in ALL or not isinstance(p.get('id'),str) or not p['id']:continue
        subset.append(p)
    return subset

def build(d,ids,gs,c,catalogue,link,proof=None):
    questions=[];plans=[];rows=[];locks=set()
    profiles=catalogue.get('eis_profiles',[])
    if c['shared'] and not c['joint']:raise ValueError('共享参数需要 joint=true')
    if c['joint']:
        if len(ids)<2:questions.append('联合拟合至少需要两张谱，请再选择一张。')
        if len(ids)>32:raise ValueError('请将联合拟合拆为每组至多 32 谱')
        if not c['shared']:questions.append('哪些参数有依据可在这些谱间共享？请指定名称，或改为逐谱拟合。')
        if set(c['shared']) & c['fixed'].keys():questions.append('同一参数不能同时固定和共享估计，请选择一种。')
    if link.get('status')=='conflict':questions.append('电芯身份存在冲突，请先核对文件和电芯编号。')
    for i in ids:
        local=c['segments'].get(str(i),{});cfg={**c,**local}
        for field in ('initial','bounds','sample_context'):cfg[field]={**c[field],**local.get(field,{})}
        ctx=conditions(d,gs[i-1],cfg,link.get('cell',{}))
        row=dict(spectrum=i,**ctx,dictionary_version=catalogue.get('version'),profile_id=None)
        state='off' if cfg['prior_mode']=='off' else 'no_profiles'
        p={}
        if cfg['prior_mode']!='off' and (profiles or cfg['prior_mode']=='required' or cfg['profile_id'] or catalogue.get('error')):
            missing=[k for k in CONTEXT[:4] if k not in ctx]
            if catalogue.get('error') or not isinstance(profiles,list):
                state='unavailable';questions.append('无法验证拟合字典，请恢复连接或经人工决定停用字典。')
            elif not profiles:
                state='missing';questions.append('尚无可用的已审核参数字典，请配置字典或人工给定初值、边界并停用字典。')
            elif missing:
                state='incomplete';questions.append(f'第 {i} 谱请确认 '+', '.join(missing)+'。')
            else:
                matches=choose(cfg,ctx,profiles)
                if not matches:
                    state='unmatched';questions.append(f'第 {i} 谱没有覆盖电极、电解液、通道、温度范围和电路的审核条目。请核实条件或手动指定并停用字典。')
                elif len(matches)>1:
                    state='ambiguous';questions.append(f'第 {i} 谱匹配多条，请核对并指定 profile_id，候选 '+', '.join(t['id'] for t in matches[:10]))
                else:
                    p=matches[0];state='matched';row['profile_id']=p['id']
                    if set(p)-{'id','approved','model','channel','system','cathode','anode','electrolyte','temperature_C','soc_pct','cycle','initial','bounds','ask_fixed'}:
                        raise ValueError('审核条目出现未定义字段或固定值，请检查字典')
                    for k in ['initial','bounds']:validate_extra(k,p.get(k,{}))
                    validate_extra('shared',p.get('ask_fixed',[]))
                    locks.update(p.get('ask_fixed',[]))
                    cfg['model']=p['model']
                    for k in ['bounds','initial']:
                        cfg[k]={**p.get(k,{}),**cfg[k]}
        row['dictionary_status']=state
        if state=='matched':
            row['matched_temperature_C']=p['temperature_C']
            row['requested_locks']=p.get('ask_fixed',[])
        row['model']=cfg['model'];row['initial']=cfg['initial'];row['bounds']=cfg['bounds']
        row['manual_overrides']={k:list(cfg0) for k in ['initial','bounds'] if (cfg0:={**c[k],**local.get(k,{})})}
        keys=set(cfg['initial'])|set(cfg['bounds'])|set(c['fixed'])|set(c['shared'])|set(p.get('ask_fixed',[]))
        if cfg['model']=='auto' and (keys or c['joint']):
            questions.append('请指定可比较的电路，例如 R0-RQ 或 R0-RQ-RQ。')
        elif cfg['model']!='auto':
            diff=keys-set(parameter_names(cfg['model']))
            if diff:questions.append('参数与电路不一致，请核对 '+', '.join(sorted(diff)))
        for k,(lo,hi) in cfg['bounds'].items():
            v=c['fixed'].get(k,cfg['initial'].get(k))
            if v is not None and not lo<=v<=hi:questions.append(f'第 {i} 谱 {k} 越界，请修改数值或边界。')
        rows.append(row);plans.append(cfg)
    if c['joint'] and len({(u['model'],u['weight']) for u in plans})>1:
        questions.append('联合拟合需统一电路和权重，请检查各谱设置。')
    for k in c['shared']:
        boxes=[u['bounds'].get(k,limits(k)) for u in plans]
        low,high=max(b[0] for b in boxes),min(b[1] for b in boxes)
        if low>=high:questions.append('各谱共享范围没有交集，请核对 '+k)
        elif any(k in u['initial'] and not low<=u['initial'][k]<=high for u in plans):
            questions.append('共享参数初值不在公共范围，请补充 '+k)
    missing=sorted(k for k in locks|set(c['fixed']) if c['fixed'].get(k) is None)
    if missing:questions.append('请直接给出需要固定的数值和单位 '+', '.join(missing)+'。字典不会代填。')
    token=None
    if c['fixed'] and not missing and not questions:
        basis=[d.sha,rows,c['fixed'],c['channel'],c['rows'],c['shared'],link.get('cell',{}).get('id'),link.get('requested_id')]
        token=hashlib.sha256(json.dumps(basis,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
        if not c['confirm_fixed'] or token!=proof:
            questions.append('请确认所有所选谱均按以下数值固定 '+', '.join(f'{k} = {v}' for k,v in c['fixed'].items())+'。也可修改数值或取消固定。')
    return plans,rows,list(dict.fromkeys(questions)),token
