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
    data=r.get('measurement',{});raw=data.get('values',{})
    data_labels={'cell_id':'电芯','acquisition_local':'采集时间','electrode_material':'电极材料（未分极性）','electrolyte':'电解液','cathode':'正极','anode':'负极','reference_electrode':'参比'}
    identified=[name+' '+literal(raw[key]) for key,name in data_labels.items() if key in raw]
    for k,name,unit in [('temperature_C','实测温度','°C'),('Ewe_V','Ewe','V'),('current_mA','电流','mA'),('time_s','记录时间','s')]:
        z=data.get('measured',{}).get(k)
        if z:identified.append(name+' '+show(z['min'])+(' 至 '+show(z['max']) if z['min']!=z['max'] else '')+' '+unit)
    if data.get('spectrum_count'):identified.append(str(data['spectrum_count'])+' 张谱')
    if 'frequency_Hz' in data.get('measured',{}):
        f=data['measured']['frequency_Hz'];identified.append('频率 '+show(f['min'])+' 至 '+show(f['max'])+' Hz')
    if data.get('files'):
        out.append(table(['文件','来源','采集时间','行数'],[(n,v['name'],v.get('values',{}).get('acquisition_local'),v['rows']) for n,v in enumerate(data['files'][:12],1)]))
    if identified:out.append('**文件记录**　'+'　·　'.join(identified))
    if t.get('conditions'):
        cells=t['conditions']
        labels={'no_profiles':'无范围表','off':'人工模式','incomplete':'缺条件','missing':'缺字典','ambiguous':'多个候选','unmatched':'未命中','unavailable':'不可用'}
        out.append(table(['谱','文件','温度 / °C','SOC / %','循环','电解液','正极','负极','字典条目'],
            [[v.get(k) for k in ['spectrum','file_index','temperature_C','soc_pct','cycle','electrolyte','cathode','anode']]+[v.get('profile_id') or labels.get(v['dictionary_status'],'—')] for v in cells[:12]]))
    if data.get('scans'):
        out.append(table(['谱','文件','频点','最低 Hz','最高 Hz','温度 / °C','SOC / %','循环'],[[v.get(k) for k in ('spectrum','file_index','n','fmin_Hz','fmax_Hz','temperature_C','soc_pct','cycle')] for v in data['scans'][:12]]))
    if r['status']=='inspected':
        if r.get('block_reason'):out.append(literal(r['block_reason'])+' '+literal(r['remedy']))
        out.append('仅提取文件信息，未拟合。未记录的材料、温度和 SOC 不作推测。')
    if t.get('global_fit'):
        g=t['global_fit'][0]
        out.append('**联合拟合**　'+str(g['n_spectra'])+' 张谱，共享 '+literal(', '.join(g['shared']))+
                   '，共 '+str(g['free'])+' 个自由参数，雅可比秩 '+str(g['rank'])+'。')
        out.append(table(['谱','参数','估值 / SI','局部标准误','范围'],[(p['spectrum'],p['parameter'],p['value'],p['local_se'],{'local':'逐谱','shared':'共享','fixed':'已固定'}[p['scope']]) for p in t['parameters'][:32]]))
    if t.get('parameters') and not t.get('global_fit') and any(v.get('profile_id') or v.get('manual_overrides') for v in t.get('conditions',[])):
        out.append(table(['谱','参数','初值','下界','上界','局部标准误'],[(q['spectrum'],q['parameter'],q.get('initial'),q.get('lower'),q.get('upper'),q.get('local_se')) for q in t['parameters'][:12]]))
    if r.get('fixed_confirmed'):out.append('已按你确认的数值固定 '+literal(r['settings']['fixed'])+'。')
    if r.get('questions'):
        out.append('**请补充或确认，当前没有拟合结果**\n\n'+'\n'.join('- '+literal(q) for q in r['questions'][:8]))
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
            if 'Rp_ohm' in s:a['Rp（支路和）/ Ω']=s['Rp_ohm']
            if 'sigma_ohm_s-0.5' in s:a['σ / Ω·s⁻⁰·⁵']=s['sigma_ohm_s-0.5']
            return a
        now=values(r,s);before=values(p,old) if old else {}
        segment=f"第 {i} 谱，已选 {len(spectra)} 谱。" if len(spectra)>1 or i!=1 else ''
        if 'model' in s:
            headline=f"按 **{s['model']}** 拟合，采用{now['权重']}，纳入 **{s['n']}** 个频点"
            if old and old.get('n')!=s['n']:headline+=f"（上次 {old['n']} 个）"
            headline+=f"。R₀ 为 **{show(s['R0_ohm'])} Ω**，相对 RMS 为 **{show(s['rms_pct'])}%**。"
            if len(spectra)>1:headline=f'第 {i} 谱'+headline
            if t.get('global_fit'):
                headline=f"**{len(spectra)} 张谱联合拟合**，共 {sum(x['n'] for x in spectra)} 个有效频点。"+headline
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
    if t.get('decisions'):
        verdict={'conditional':'有条件采用','descriptive':'描述性','review':'待复核','withheld':'暂不定量'}
        routes={'early_sqrt':'短时 √t','long_time':'长时尾段','finite_slab':'有限平板反演','withheld':'未采用'}
        target=None
        evidence=t['decisions'][:4]
        if focus:
            target=next((v for v in t['decisions'] if v['target'].split()[-1]==str(focus)),None)
            if target and target not in evidence:evidence=evidence[:3]+[target]
        out.append(table(['对象','方法','判断','证据','局限'],[
            [v['target'],routes.get(v['route'],v['route']),verdict[v['verdict']],v['evidence'],v['limits']] for v in evidence]))
        out.append('**建议下一步**　'+' '.join(dict.fromkeys(literal(v['next_experiment']) for v in evidence)))
    groups=[
      ('cycles','sequence',[('cycle','圈次'),('charge_mAh','充电 / mAh'),('discharge_mAh','放电 / mAh'),('CE_pct','CE / %'),('energy_efficiency_pct','能量效率 / %'),('retention_pct','保持率 / %')]),
      ('cv_scaling','direction',[('direction','扫描方向'),('n','分支数'),('b','峰电流幂指数'),('r2','R²')]),
      ('pulses','step',[('step','脉冲'),('polarization_mV','极化 / mV'),('R_10s_ohm','R 10 s / Ω'),('start_s','起点 / s'),('end_s','终点 / s'),('r2','R²'),('D_app_cm2_s','D表观 / cm²·s⁻¹')]),
      ('pitt','step',[('step','阶跃'),('E_V','电位 / V'),('start_s','起点 / s'),('end_s','终点 / s'),('tau_decay_s','τ / s'),('r2','R²'),('D_app_cm2_s','D表观 / cm²·s⁻¹')]),
      ('pairs','cycle',[('cycle','圈次'),('Epa_V','氧化峰 / V'),('Epc_V','还原峰 / V'),('delta_Ep_mV','峰间距 / mV')]),
      ('peaks','branch',[('branch','分支'),('cycle','圈次'),('E_peak_V','峰位 / V'),('I_raw_mA','原始 / mA'),('I_net_mA','净峰 / mA')]),
      ('cottrell','step',[('step','阶跃'),('start_s','起点 / s'),('end_s','终点 / s'),('slope_mA_sqrt_s','斜率 / mA·√s'),('intercept_mA','截距 / mA'),('r2','R²')]),
      ('tafel','branch',[('branch','分支'),('b_mV_dec','斜率 / mV·dec⁻¹'),('r2','R²')]),
      ('steps','step',[('step','工步'),('kind','标记'),('duration_s','时长 / s'),('end_V','末电位 / V'),('Q_mAh','电量 / mAh'),('tail_mV_min','尾段 / mV·min⁻¹')])]
    for key,ident,fields in groups:
        rows=t.get(key,[])
        if not rows or (key=='steps' and t.get('cycles')):continue
        selected=slice_rows(rows,focus,ident)
        if kind=='HPPC':fields=[(k,v) for k,v in fields if k in ['step','polarization_mV','R_10s_ohm']]
        out.append(table([col for k,col in fields],[[z.get(k) for k,col in fields] for z in selected]))
        if len(rows)>len(selected):out.append('共 '+str(len(rows))+' 条，显示其中 '+str(len(selected))+' 条。')
        notes.extend(z['review'] for z in selected if z.get('review'))
    if any(v['delta_Ep_mV']<=0 for v in t.get('pairs',[])):
        notes.insert(0,'峰序异常，检查电流符号、基线与配对。')
    if kind=='CV' and not t.get('pairs'):notes.append('未得到可直接配对的峰，请核对分支和电位窗口。')
    if previous and not t.get('eis') and r['status'] not in ('blocked','needs_input'):
        diffs=r.get('changes',[])
        if diffs:
            out.append(table(['段号','变化项','上次','本次'],[(v.get('step',v.get('branch',v.get('cycle',v.get('sequence')))),v['key'],v['before'],v['after']) for v in diffs[:6]]))
        else:out.append('未检出可逐项比较的数值变化，请查看本次分段和窗口。')
    if r['status']=='blocked':
        out.append('**已停止拟合**　'+literal(r.get('block_reason','请核对是否来自同次测试、导出是否包含全行及列单位。'))+' '+literal(r.get('remedy','')))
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
    if t.get('decisions'):
        meta['decisions']=t['decisions'][:32]
        if focus and target and target not in meta['decisions']:meta['decisions'][-1]=target
    if data:meta['measurement']={k:v for k,v in data.items() if k not in ('files','scans')}
    if t.get('conditions'):meta['conditions']=t['conditions'][:32]
    if r.get('questions'):meta.update(questions=r['questions'],awaiting_fixed=bool(r.get('fixed_proposal')))
    if t.get('global_fit'):meta['global_fit']=t['global_fit'][0]
    if basis:meta['method_basis']=basis
    if state in ['missing','matched'] and r['status'] not in ('blocked','needs_input','inspected'):meta['fields']=link['fields']
    return dict(type='analysis',markdown='\n\n'.join(out),meta=meta,artifacts=artifacts)
