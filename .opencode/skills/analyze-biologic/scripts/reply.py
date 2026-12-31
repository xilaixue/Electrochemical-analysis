"""One chat response with optional, host-resolved artifacts. No client or network access."""
import re
from export import show,STATUS,DB

def literal(v):
    # File names, field labels and gateway strings are always inert text.
    t=' '.join(show(v).split())[:250]
    return re.sub(r'([\\_*!\[\]<>|~#\x60])',r'\\\1',t)

def table(columns,rows):
    return '\n'.join(['| '+' | '.join(columns)+' |','|'+'---|'*len(columns)]+
                     ['| '+' | '.join(literal(x) for x in row)+' |' for row in rows])

def group(t,key):
    return next((v for v in t if key(v)),None)

def slice_rows(rows,focus,key):
    first=rows[:4]
    if focus and not any(r.get(key)==focus for r in first):
        target=group(rows,lambda v:v.get(key)==focus)
        if target:first=first[:3]+[target]
    return first

def render(r,previous=None):
    info=r['classification'];kind=info['method'];t=r['tables'];focus=r['settings']['plot_segment']
    demo=r['source_kind']=='synthetic';link=r['link'];state=link['status']
    header=('合成数据 · ' if demo else '')+kind+(' 候选' if info['confidence']=='medium' else '')
    out=['**'+header+'**　'+literal(r['name'])+'　·　'+STATUS[r['status']]]
    notes=[]
    if not previous and info.get('evidence'):out.append('，'.join(map(literal,info['evidence'][:3]))+'。')
    check=r.get('comparison')
    if check:
        if check['status']=='PASS':
            out.append(f"MPR 与 MPT 的 {len(check['fields'])} 个核对字段共 {check['n']} 行，对照 **PASS**。")
        else:out.append('MPR / MPT 对照 **'+check['status']+'**，主文件 '+str(check['n'])+' 行，对照 '+str(check['reference_n'])+' 行。')
        if check.get("issue"):out.append(literal(check["issue"]))
        bad=[a for a in check.get('fields',[]) if a.get('first_bad_row')]
        if bad:
            first=min(bad,key=lambda a:a['first_bad_row'])
            out.append('首个差异在第 '+str(first['first_bad_row'])+' 行，字段 '+literal(first['field'])+'。')
    if previous:
        changes=r.get('changed_settings',{})
        names={'fmin_Hz':'最低频率','fmax_Hz':'最高频率','weight':'权重','model':'电路','rows':'数据行','method':'方法','segments':'分段设置'}
        if not t.get('eis'):out.append('已保留原结果。本次调整了'+'、'.join(literal(names.get(k,k)) for k in changes)+'。' if changes else '已保留原结果，计算设置未变。')
    if t.get('eis'):
        spectra=t['eis'];s=group(spectra,lambda v:v['spectrum']==focus) or spectra[0];i=s['spectrum']
        p=previous or {};old=group(p.get('tables',{}).get('eis',[]),lambda a:a['spectrum']==i)
        if p and (p['settings']['rows']!=r['settings']['rows'] or p['settings']['channel']!=r['settings']['channel']):old=None
        def values(z,s):
            settings=z['settings']; num=str(s['spectrum'])
            lo={**settings,**settings['segments'].get(num,{})}
            mode={'modulus':'模值加权','uniform':'等权'}.get(s.get('weight',lo['weight']))
            a={'电路':s.get('model'),'权重':mode,'有效点 / 排除点':str(s.get('n',0))+' / '+str(s.get('excluded',0)),
               '相对 RMS / %':s.get('rms_pct'),'KK RMS / %':s.get('KK_rms_pct')}
            for v in z['tables'].get('parameters',[]):
                if v['spectrum']==i:
                    name=v['parameter'].replace('W_ohm_s-0.5','W / Ω·s⁻⁰·⁵').replace('_ohm',' / Ω').replace('_S_s^n',' / S·sⁿ').replace('_F',' / F').replace('_H',' / H')
                    a[name]=v['value']
            if 'sigma_ohm_s-0.5' in s:a['σ / Ω·s⁻⁰·⁵']=s['sigma_ohm_s-0.5']
            return a
        now=values(r,s);before=values(p,old) if old else {}
        segment=f"第 {i} 谱，已选 {len(spectra)} 谱。" if len(spectra)>1 or i!=1 else ''
        if 'model' in s:
            headline=f"按 **{s['model']}** 拟合，采用{now['权重']}，纳入 **{s['n']}** 个频点"
            if old and old.get('n')!=s['n']:headline+=f"（上次 {old['n']} 个）"
            headline+=f"。R₀ 为 **{show(s['R0_ohm'])} Ω**，相对 RMS 为 **{show(s['rms_pct'])}%**。"
            out.insert(1,headline)
        spec={**r['settings'],**r['settings']['segments'].get(str(i),{})}
        if (spec['fmin_Hz'],spec['fmax_Hz'])!=(0,1e12):
            segment+=f"指定频段 {spec['fmin_Hz']:g}–{spec['fmax_Hz']:g} Hz。"
        def freq(v):return f'{v:.0f}' if v>=100000 and v==round(v) else f'{v:.5g}'
        if 'fmin_Hz' in s:segment+='实际入选 '+freq(s['fmin_Hz'])+'–'+freq(s['fmax_Hz'])+' Hz。'
        if segment:out.append(segment)
        if old:
            stable=old.get('model')==s.get('model')
            if not stable:notes.append('电路已变，更换支路后同名参数的物理含义需重新核对。')
            out.append(table(['指标','上次','本次'],[(key,before.get(key),now.get(key)) for key in dict.fromkeys([*now,*before])]))
            if any(old.get(k)!=s.get(k) for k in ('n','weight','fmin_Hz','fmax_Hz','excluded')) or any(k in r.get('changed_settings',{}) for k in ['spectra','exclude_Hz','segments']):
                notes.append('拟合范围或权重有变化，不能凭 RMS 或 AICc 判断哪个版本更好。')
        else:out.append(table(['指标','本次'],now.items()))
        notes.append(s.get('review',''))
        if len(spectra)>1:
            out.append(table(['谱','电路','有效点','R₀ / Ω','RMS / %'],[(q['spectrum'],q.get('model'),q.get('n'),q.get('R0_ohm'),q.get('rms_pct')) for q in slice_rows(spectra,i,'spectrum')]))
            flagged=sum(not q.get('review','').startswith('数值筛查') for q in spectra)
            if flagged:notes.append(f'{flagged} 个谱需复核，详见导出明细。')
    groups=[
      ('pulses','step',[('step','脉冲'),('polarization_mV','极化 / mV'),('R_10s_ohm','R 10 s / Ω'),('start_s','起点 / s'),('end_s','终点 / s'),('r2','R²'),('D_app_cm2_s','D表观 / cm²·s⁻¹')]),
      ('pitt','step',[('step','阶跃'),('E_V','电位 / V'),('start_s','起点 / s'),('end_s','终点 / s'),('tau_decay_s','τ / s'),('r2','R²'),('D_app_cm2_s','D表观 / cm²·s⁻¹')]),
      ('pairs','cycle',[('cycle','圈次'),('Epa_V','氧化峰 / V'),('Epc_V','还原峰 / V'),('delta_Ep_mV','峰间距 / mV')]),
      ('peaks','branch',[('branch','分支'),('cycle','圈次'),('E_peak_V','峰位 / V'),('I_raw_mA','原始 / mA'),('I_net_mA','净峰 / mA')]),
      ('cottrell','step',[('step','阶跃'),('start_s','起点 / s'),('end_s','终点 / s'),('slope_mA_sqrt_s','斜率 / mA·√s'),('intercept_mA','截距 / mA'),('r2','R²')]),
      ('tafel','branch',[('branch','分支'),('b_mV_dec','斜率 / mV·dec⁻¹'),('r2','R²')]),
      ('steps','step',[('step','工步'),('kind','标记'),('duration_s','时长 / s'),('end_V','末电位 / V'),('Q_mAh','电量 / mAh'),('tail_mV_min','尾段 / mV·min⁻¹')])]
    for key,ident,fields in groups:
        rows=t.get(key,[])
        if not rows:continue
        selected=slice_rows(rows,focus,ident)
        if kind=='HPPC':fields=[(k,v) for k,v in fields if k in ['step','polarization_mV','R_10s_ohm']]
        out.append(table([col for k,col in fields],[[z.get(k) for k,col in fields] for z in selected]))
        if len(rows)>len(selected):out.append('共 '+str(len(rows))+' 条，显示其中 '+str(len(selected))+' 条。')
        notes.extend(z['review'] for z in selected if z.get('review'))
    if any(v['delta_Ep_mV']<=0 for v in t.get('pairs',[])):
        notes.insert(0,'峰序异常，检查电流符号、基线与配对。')
    if kind=='CV' and not t.get('pairs'):notes.append('未得到可直接配对的峰，请核对分支和电位窗口。')
    if previous and not t.get('eis') and r['status']!='blocked':
        diffs=r.get('changes',[])
        if diffs:
            out.append(table(['段号','变化项','上次','本次'],[(v.get('step',v.get('branch',v.get('cycle'))),v['key'],v['before'],v['after']) for v in diffs[:6]]))
        else:out.append('未检出可逐项比较的数值变化，请查看本次分段和窗口。')
    if r['status']=='blocked':out.append('已停止拟合。请核对是否来自同次测试、导出是否包含全行及列单位。')
    if state=='matched':out.append('已关联电芯 **'+literal(link['cell']['id'])+'**，未提交入库。')
    elif not demo:
        out.append('电芯关联 · '+DB.get(state,state)+'。'+({'missing':'可在本对话补充电芯信息，先生成草稿。','ambiguous':'请确认唯一电芯编号。','unavailable':'查询未成功，请稍后复查。','conflict':'先核对主键和文件索引。'}.get(state,'')))
    notes=list(dict.fromkeys(z for z in [*r['notes'],*notes] if z and not z.startswith('合成数据，仅作')))
    if notes:out.append('**复核提示**\n\n'+'\n'.join('- '+literal(z) for z in notes[:6]))
    basis=r.get('method_basis')
    if basis:
        out.append('**方法复核**　'+literal(basis['review']))
        guide='教材导读 · Bard & Faulkner，第 2 版 §'+literal(basis['sections'])
        if basis['supplemental']:guide+='　·　专项资料见报告的「方法依据」'
        out.append(guide)
    if demo:out.append('本次为合成验证，未查询 Archive，禁止入库。')
    artifacts=[{'name':f,'role':'image' if f=='plot.png' else 'file'} for f in r['artifacts']]
    meta=dict(run_id=r['run_id'],parent_id=r.get('parent_id'),synthetic=demo,method=kind,status=r['status'],link_status=state,
              comparison=(check or {}).get('status'),changed_settings=r.get('changed_settings',{}))
    if basis:meta['method_basis']=basis
    if state in ['missing','matched'] and r['status']!='blocked':meta['fields']=link['fields']
    return dict(type='analysis',markdown='\n\n'.join(out),meta=meta,artifacts=artifacts)
