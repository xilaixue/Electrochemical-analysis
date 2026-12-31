"""Evidence and a discriminating follow-up for each decision, fit or refusal."""


def describe(m,t):
    out=[]
    def add(target,route,verdict,evidence,limits,next_test):
        out.append(dict(target=target,route=route,verdict=verdict,evidence=evidence,
                        limits=limits,next_experiment=next_test))
    def num(x):
        return '未测' if x is None else f'{x:.3g}'
    for r in t.get('eis',[]):
        model=r.get('model','暂无电路')
        kk=r.get('KK_rms_pct')
        peaks=r.get('drt_peak_Hz',[])
        evidence=f"KK RMS {num(kk)}%，留频 RMS {num(r.get('holdout_rms_pct'))}%"
        if 'runner_up' in r:evidence+=f"，次选 {r['runner_up']}，ΔAICc {num(r['delta_aicc'])}"
        if r.get('drt_status')=='screen':evidence+='，DRT 峰 '+', '.join(map(num,peaks))+' Hz'
        else:evidence+='，DRT '+r['drt_status']
        status='conditional' if r['review'].startswith('数值筛查') else 'review' if 'model' in r else 'withheld'
        if kk is None or 'model' not in r:
            task='增加独立频点和频宽，核对复阻抗单位与符号。'
        elif kk>2 or r['KK_max_pct']>5 or r['KK_mu']>=.85:
            task='待开路电位稳定后，用两档小扰动重复测谱，核对幅值依赖与低频漂移。'
        elif r['conditional_check']!='pass':
            task='在留频残差大的频段加密复测，比较缩窄频段后参数是否稳定。'
        elif r.get('delta_aicc',100)<2 or '双弧' in r['review'] or 'RQ-RQ' in model:
            task='在重叠弧两侧扩频，做同 SOC 变温复测，比较单弧与双弧。'
        elif model.startswith('L-'):
            task='短路夹具并复测高频，区分引线电感与样品响应。'
        elif 'Randles' in model or '-W' in model:
            task='稳态下扩展低频，检验扩散尾是否转折，再与独立滴定数据比较。'
        elif r['selection']=='global constraint':
            task='解除共享约束逐谱重算，检查各温度或 SOC 是否存在系统偏差。'
        else:task='在相同温度与 SOC 下复测，改变扰动幅度检验线性，再用对称或三电极测量核对归属。'
        add('谱 '+str(r['spectrum']),model,status,evidence,r['review'],task)
    if m in ('PITT','GITT'):
        for r in t.get('pulses',t.get('pitt',[])):
            review=r['review']
            accepted=r['D_app_cm2_s'] is not None
            evidence='候选窗 R² '+num(r.get('r2'))
            if m=='GITT':
                evidence+=f"，稳定窗 {r.get('stable_windows',0)}/{r.get('windows_checked',0)}，短时估算 Fo {num(r.get('Fo_pulse'))}"
                evidence+='，静置'+('通过' if r.get('quasi_equilibrium') else '未通过')
            else:evidence+='，尾窗起点 Fo '+num(r.get('Fo_start'))
            if 'relax_error_fraction' in r:evidence+='，弛豫偏差 '+num(100*r['relax_error_fraction'])+'%'
            if r.get('inverse'):evidence+='，反演留出误差 '+num(r['inverse']['holdout_error'])
            if '无法预测弛豫' in review:
                task='改变脉宽和激励幅度，采集完整断流响应，用 EIS 与相态证据排查额外过程。'
            elif '相变' in review or '反向' in review:
                task='缩小滴定增量并比较正反向 OCV，配合 dQ/dV 或原位衍射核对相变。'
            elif '静置' in review:
                task='延长前后静置并加密尾段采样，比较延长前后的平衡电位。'
            elif not accepted and any(s in review for s in ('动力学','快速','偏移')):
                task='加密阶跃前后采样，减小激励并用电流中断或 EIS 独立估计快速极化。'
            elif any(s in review for s in ('平板','长度','协议','体系','Ewe')) and '反演' not in review:
                task='核实滴定工步、参比与单相几何，独立测量有效长度，必要时改用三电极。'
            elif m=='PITT':
                task='记录阶跃前电位与首点延迟，测背景电流，延长恒电位保持并用较小阶跃复测。'
            elif r.get('route')=='early_sqrt':
                task='在同一荷电状态缩短脉冲并降低电流，比较窗口斜率和表观 D 是否一致。'
            else:task='在同一荷电状态改变脉宽，保留早期脉冲和完整弛豫，检查能否由同一 D 预测。'
            add(('脉冲 ' if m=='GITT' else '阶跃 ')+str(r['step']),r['route'],
                'conditional' if accepted else 'withheld',evidence,review,task)
    for r in t.get('branches',[]):
        stable=r.get('baseline_stable') and r.get('scan_linear_r2',0)>.995
        evidence=f"峰数 {r.get('n_peaks',0)}，备选基线峰数 {num(r.get('alternate_peak_count'))}，位移 {num(r.get('alternate_shift_mV'))} mV"
        add('分支 '+str(r['branch']),'CV','descriptive' if stable else 'review',evidence,
            '峰匹配与可逆性须独立验证' if stable else '基线、峰数或扫速线性待复核',
            '保持电极和历史一致，采集至少三档扫速检验峰电流标度。' if stable else '采集空白背景，降低扫速并限定同一反应的峰窗。')
    for r in t.get('cycles',[]):
        valid='retention_pct' in r
        add('循环 '+num(r['cycle']),'GCPL','descriptive' if valid else 'review',
            'CE '+num(r.get('CE_pct'))+'%，容量保持率 '+num(r.get('retention_pct'))+'%',r['review'],
            '在同温、同倍率与同截止条件下重复参考循环，分离工况变化与衰减。' if valid else '核对充电符号、圈界、采样中断和完整充放电对。')
    if not out or m=='MIXED':
        routes={
            'CA':('Cottrell','双电层与对流可能改变斜率','记录阶跃时钟与空白背景，改变阶跃大小检查斜率稳定性。'),
            'LSV':('LSV / Tafel','未排除传质限制与未补偿电阻','改变扫速或转速，测量未补偿电阻，核实活化控制区。'),
            'HPPC':('HPPC','脉冲电阻包含时间依赖极化','在相同 SOC 与温度下重复不同脉宽，记录切换点。'),
            'OCV':('OCV','漂移不等于热力学平衡','延长静置，对比相邻尾窗漂移并记录温度。'),
            'CP':('CP','仅描述电流和电位响应','复测恒流段并记录开路与断流响应。'),
            'MIXED':('分段','多技术不能整体套用同一模型','按协议与行号分段，核对各工步起点。')}
        route,limit,test=routes.get(m,('待核实','缺可解释的分段或方法','补充原始协议、时间、电流、电位和单位，明确分析对象。'))
        signals=t.get('cottrell') or t.get('tafel') or t.get('steps') or []
        bad=any(not v.get('screen_pass',True) for v in signals)
        if m=='LSV' and t.get('tafel'):bad=any(not v['review'].startswith('待确认') for v in signals)
        add(m,route,('review' if bad else 'descriptive') if signals else 'withheld',
            f'记录 {len(signals)} 个分段',limit,test)
    return out
