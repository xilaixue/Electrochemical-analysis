"""Private, local renders. Reports carry input hashes and resolved settings."""
from pathlib import Path
import html,base64,csv,re,threading,os,json
import numpy as np
from analysis_engine import clean,dump,LABELS

TABLE={'decisions':'依据和后续实验','drt':'DRT','cycles':'循环汇总','ica':'增量容量','cv_scaling':'扫速标度',
'semi_integral':'半积分','conditions':'逐谱条件与字典','global_fit':'全局拟合','eis':'阻抗谱','parameters':'拟合参数','circuits':'候选电路','impedance':'逐频残差','steps':'工步',
'pulses':'脉冲','pitt':'电位阶跃','fit_points':'回归点','branches':'扫描分支','peaks':'候选峰','pairs':'峰间距','tafel':'Tafel','cottrell':'Cottrell'}
STATUS={'needs_input':'等候用户补充','ready':'分析完成','review':'待复核','blocked':'对照异常，暂停拟合','inspected':'已识别'}
DB={'synthetic':'合成数据 · 禁止入库','missing':'待补录','matched':'已关联','ambiguous':'候选待确认','conflict':'编号冲突','unavailable':'查询不可用','unconfigured':'未接入'}
LOCK=threading.Lock()
def show(x):
    if x is None:return '—'
    if isinstance(x,float):return f'{x:.6g}'
    return str(x)
def keys(rows):
    return list(dict.fromkeys(k for row in rows for k in row))
def render(r,d,folder):
    with LOCK:
        import matplotlib as mpl
        mpl.use('Agg')
        from matplotlib import pyplot as plt
        from matplotlib import font_manager as fm
        face=next((x for x in ('Microsoft YaHei','Noto Sans CJK JP','SimHei','Arial Unicode MS','DejaVu Sans') if any(f.name==x for f in fm.fontManager.ttflist)), 'DejaVu Sans')
        navy='#163652';green='#007f77';orange='#cc562e';gray='#7790a3'
        mpl.rcParams.update({'font.family':face,'axes.spines.right':False,'axes.spines.top':False,'axes.grid':True,
          'grid.color':'#e5ebee','grid.linewidth':.7,'axes.edgecolor':'#c6d1d9','axes.axisbelow':True,
          'font.size':10,'axes.labelcolor':navy,'xtick.color':navy,'ytick.color':navy,'text.color':navy,
          'axes.titlelocation':'left','axes.titleweight':'bold','axes.titlecolor':navy,'axes.unicode_minus':False,
          'text.parse_math':True,'legend.frameon':False,'legend.fontsize':9})
        t=r['tables'];a=d.a;m=r['classification']['method'];c=r['settings'];num=c['plot_segment']
        isE='eis' in t
        focus=num or (t['eis'][0]['spectrum'] if isE else None)
        drt=[item for item in t.get('drt',[]) if item['spectrum']==focus]
        extra=drt and ('global_fit' not in t or num)
        if extra:fig,ax=plt.subplots(3,2,figsize=(11.6,10.3))
        elif isE or 'fit_points' in t or 'cycles' in t:fig,ax=plt.subplots(2,2,figsize=(11.6,7.3))
        else:fig,ax=plt.subplots(1,2,figsize=(11.6,4.35))
        try:
            ax=ax.ravel();A,B=ax[:2]
            title=c['chart_title'] or m+'   /   '+r['classification']['instrument']
            if r.get('source_kind')=='synthetic':title='合成数据    ·    '+title
            def pair(axis,title,x,y):
                axis.set_title(title,pad=10);axis.set_xlabel(x);axis.set_ylabel(y)
            if isE and 'global_fit' in t and not num:
                styles=plt.get_cmap('viridis')
                all_specs=t['eis']
                for j,row in enumerate(all_specs):
                    i=row['spectrum'];pts=[q for q in t['impedance'] if q['spectrum']==i and q['used']]
                    typ=next(q for q in t['conditions'] if q['spectrum']==i)
                    color=styles((j+.25)/(len(all_specs)+.5))
                    tag=f'#{i}'+('   '+show(typ['temperature_C'])+' °C' if 'temperature_C' in typ else '')
                    tag+=('   SOC '+show(typ['soc_pct'])+'%' if 'soc_pct' in typ else '')
                    vals=lambda name:np.array([q[name] for q in pts],float)
                    f=vals('f_Hz');z=vals('Re_ohm')+1j*vals('Im_ohm');p=vals('fit_Re')+1j*vals('fit_Im')
                    A.plot(z.real,-z.imag,'o',mfc='white',mec=color,ms=4)
                    A.plot(p.real,-p.imag,color=color,lw=1.6,label=tag)
                    B.semilogx(f,np.hypot(vals('res_Re_pct'),vals('res_Im_pct')),color=color,lw=1,marker='.',ms=3)
                    for axis,fn in [(ax[2],abs),(ax[3],lambda x:np.angle(x,deg=True))]:
                        axis.semilogx(f,fn(z),'o',mfc='white',mec=color,ms=3.5)
                        axis.semilogx(f,fn(p),color=color,lw=1.35)
                if len(all_specs)<=8:A.legend(loc='best')
                A.set_aspect('equal',adjustable='datalim')
                pair(A,'Nyquist    /    points + global fit','Re Z / Ω','−Im Z / Ω')
                pair(B,'Complex residual magnitude','Frequency / Hz','|ΔZ| / |Z|   (%)')
                pair(ax[2],'Bode magnitude','Frequency / Hz','|Z| / Ω');ax[2].set_yscale('log')
                pair(ax[3],'Bode phase','Frequency / Hz','Phase / °')
                title+=f"    ·    Joint fit    /    {len(all_specs)} spectra    /    Shared: "+', '.join(c['shared'])
            elif isE:
                num=num or t['eis'][0]['spectrum']
                sub=[k for k in t['impedance'] if k['spectrum']==num]
                col=lambda k:np.array([x[k] for x in sub],float)
                f=col('f_Hz');z=col('Re_ohm')+1j*col('Im_ohm');p=col('fit_Re')+1j*col('fit_Im');use=col('used')>0
                A.scatter(z.real[use],-z.imag[use],s=22,color=green,label='Data')
                if (~use).any():A.scatter(z.real[~use],-z.imag[~use],s=21,marker='x',color=gray,label='Excluded')
                A.plot(p.real,-p.imag,color=orange,lw=1.6,label='Fit')
                A.set_aspect('equal',adjustable='datalim');A.legend()
                pair(A,'Nyquist','Re Z / Ω','−Im Z / Ω')
                for u,v,lab in [(col('res_Re_pct'),green,'Re'),(col('res_Im_pct'),orange,'Im')]:
                    B.semilogx(f,u,'o-',color=v,ms=3,lw=1,label=lab)
                B.axhline(0,color=gray,lw=.8);B.legend()
                pair(B,'Complex residuals','Frequency / Hz','Residual / % of |Z|')
                for axis,fn,tag,unit in [(ax[2],abs,'Bode magnitude','|Z| / Ω'),(ax[3],lambda v:np.angle(v,deg=True),'Bode phase','Phase / °')]:
                    axis.semilogx(f[use],fn(z[use]),'o',color=green,ms=4)
                    if (~use).any():axis.semilogx(f[~use],fn(z[~use]),'x',color=gray,ms=5)
                    axis.semilogx(f,fn(p),color=orange)
                    pair(axis,tag,'Frequency / Hz',unit)
                if np.any(abs(z)>0):ax[2].set_yscale('log')
                if extra:
                    tau=[item['tau_s'] for item in drt]
                    for key,color,label in [('low_lambda_gamma',gray,'0.0001'),('high_lambda_gamma',orange,'0.01'),
                                            ('gamma_ohm_per_ln_tau',green,'0.001')]:
                        ax[4].semilogx(tau,[item[key] for item in drt],color=color,lw=1.7,label=label)
                    stable=[item for item in drt if item['stable_peak']]
                    for item in stable:ax[4].plot(item['tau_s'],item['gamma_ohm_per_ln_tau'],'o',color=green,ms=5)
                    ax[4].legend(title='λ')
                    pair(ax[4],'DRT    /    regularization sensitivity','Time constant / s','γ / Ω per ln τ')
                    held=[pt for pt in sub if 'holdout_error_pct' in pt]
                    if held:
                        ax[5].semilogx([pt['f_Hz'] for pt in held],[pt['holdout_error_pct'] for pt in held],
                                       'o-',color=orange,ms=4,lw=1.2)
                        ax[5].set_ylim(bottom=0)
                    else:ax[5].text(.2,.5,'No conditional refit')
                    pair(ax[5],'Held-out frequencies    /    fixed topology','Frequency / Hz','Prediction error / %')
                title+=f'    ·    Spectrum {num}'
            elif t.get('cycles'):
                rows=t['cycles'];seq=[v['sequence'] for v in rows]
                for axis,labels in [(A,[('charge_mAh','Charge'),('discharge_mAh','Discharge')]),
                                    (B,[('CE_pct','Coulombic'),('energy_efficiency_pct','Energy')]),
                                    (ax[2],[('retention_pct','Capacity retention')])]:
                    for (name,label),color in zip(labels,(green,orange)):
                        axis.plot(seq,[v.get(name,np.nan) for v in rows],'o-',ms=4,label=label,color=color)
                    axis.legend()
                pair(A,'Capacity','Cycle sequence','Q / mAh')
                pair(B,'Efficiency','Cycle sequence','Efficiency / %')
                pair(ax[2],'Relative to first valid discharge','Cycle sequence','Retention / %')
                if t.get('ica'):
                    sets={}
                    for v in t['ica']:sets.setdefault((v['sequence'],v['first']),[]).append(v)
                    for (seqno,_),vs in list(sets.items())[:20]:
                        ax[3].plot([v['E_V'] for v in vs],[v['dQ_dV_mAh_V'] for v in vs],
                                   color=plt.get_cmap('viridis')(seqno/(len(rows)+1)))
                    pair(ax[3],'Incremental capacity','E / V','dQ/dV (mAh/V)')
                else:ax[3].plot(a['t'],a['E'],color=green);pair(ax[3],'Potential','Time / s','E / V')
            elif m in ('CV','LSV') and 'I' in a:
                A.plot(a['E'],a['I'],color=green,lw=1.2)
                for q in t.get('peaks',[]):
                    A.scatter(q['E_peak_V'],q['I_raw_mA'],c=orange,s=30,zorder=3)
                pair(A,'Voltammogram','E / V','I / mA')
                if m=='CV' and t.get('peaks'):
                    for direct,colr in [('up',orange),('down',green)]:
                        ps=[x for x in t['peaks'] if x['direction']==direct]
                        if ps:B.scatter([x['cycle'] for x in ps],[x['E_peak_V'] for x in ps],c=colr,label=direct)
                    B.legend();pair(B,'Peak positions','Cycle','E / V')
                elif m=='LSV':
                    B.semilogy(a['E'],np.maximum(abs(a['I']),1e-18),color=green)
                    pair(B,'Absolute current','E / V','|I| / mA')
                else:
                    B.plot(a['t'],a['E'],color=navy);pair(B,'Scan program','Time / s','E / V')
            elif 't' in a and 'E' in a:
                A.plot(a['t'],a['E'],lw=1.25,color=green);pair(A,'Potential','Time / s','E / V')
                if 'I' in a:B.plot(a['t'],a['I'],lw=1.1,color=navy);pair(B,'Current','Time / s','I / mA')
                else:
                    B.plot(a['t'],1000*(a['E']-a['E'][0]),lw=1.1,color=navy);pair(B,'Potential change','Time / s','ΔE / mV')
                if t.get('fit_points'):
                    num=num or t['fit_points'][0]['step']
                    pts=[q for q in t['fit_points'] if q['step']==num]
                    if pts:
                        x=[q['x'] for q in pts];ax[2].scatter(x,[q['y'] for q in pts],s=12,color=green)
                        ax[2].plot(x,[q['predicted'] for q in pts],color=orange)
                        ax[3].plot([q['t_s'] for q in pts],[q['residual'] for q in pts],'.-',color=green)
                    else:ax[2].text(.25,.5,'No valid fit window')
                    labels={'GITT':('√t / √s','E / V','Residual / V'),
                            'PITT':('Time / s','ln(|I − Ibg| / mA)','Residual'),
                            'CA':('1/√t / (1/√s)','I / mA','Residual / mA')}
                    xlabel,ylabel,residual=labels[m]
                    if pts and pts[0]['test']=='GITT_finite':xlabel='Time since pulse onset / s'
                    pair(ax[2],f'Fit window   ·   Step {num}',xlabel,ylabel)
                    pair(ax[3],'Fit residuals','Time / s',residual)
                    ax[3].axhline(0,lw=.8,color=gray)
            else:
                for u in ax:u.axis('off')
                A.text(.1,.5,'Check the input columns')
            fig.suptitle(title,parse_math=False,ha='left',x=.065,y=.98,weight='bold',size=14)
            fig.tight_layout(pad=1.9)
            fig.savefig(folder/'plot.png',dpi=165,bbox_inches='tight',facecolor='white')
        finally:plt.close(fig)

def basis_rows(r):
    b=r.get('method_basis')
    if not b:return []
    return [('复核要点',b['review']),('理论背景',b['textbook']),('相关章节','§'+b['sections']),
            ('出版信息',b['url'])]+[(s['label'],s['url']) for s in b['supplemental']]

def excel(r,folder):
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill,Font,Alignment
    from openpyxl.utils import get_column_letter
    book=Workbook();book.remove(book.active)
    def table(name,rows):
        if not rows:return
        fields=keys(rows)
        if len(rows)>80000:rows=rows[:80000]
        ws=book.create_sheet(name);ws.freeze_panes='B2';ws.sheet_view.showGridLines=False
        for ri,row in enumerate([dict(zip(fields,fields))]+rows,1):
            for ci,key in enumerate(fields,1):
                v=row.get(key)
                if isinstance(v,(dict,list)):v=json.dumps(v,ensure_ascii=False)
                cell=ws.cell(ri,ci,v)
                if isinstance(v,str):cell.data_type='s'
                if ri==1:
                    cell.fill=PatternFill('solid',fgColor='183854');cell.font=Font(name='Calibri',bold=True,color='FFFFFF')
                elif ri%2==0 and len(rows)<10000:cell.fill=PatternFill('solid',fgColor='EFF6F7')
                if name=='方法依据' and ri>1:
                    cell.alignment=Alignment(wrap_text=True,vertical='center')
                    ws.row_dimensions[ri].height=60
                elif key=='review' or (name=='分析信息' and ci==2):
                    cell.alignment=Alignment(wrap_text=True,vertical='center');ws.row_dimensions[ri].height=36
                if isinstance(v,float):cell.number_format='0.00000E+00' if abs(v)<.001 and v!=0 else '0.0#####'
        for i,k in enumerate(fields,1):ws.column_dimensions[get_column_letter(i)].width=62 if k in ['review','内容','issues'] else max(17,len(k)+4)
        ws.auto_filter.ref=ws.dimensions;ws.row_dimensions[1].height=26
    meta={'输入':r['name'],'方法':r['classification']['method'],'判定':r['classification']['evidence'],'结果':STATUS[r['status']],
          '批次':r.get('run_id'),'数据摘要 SHA256':r['sha256'],'版本':r['version'],'备注':' / '.join(r['notes']),
          '关联':r.get('link',{}).get('status'),'电芯编号':r.get('link',{}).get('cell',{}).get('id'),
          '表格范围':'每张明细表前 80000 条，全部结果见 result.json。数据行从 1 起，时间单位 s。'}
    table('分析信息',[{'项目':k,'内容':v} for k,v in meta.items()])
    table('测试记录',[{'项目':k,'内容':v} for k,v in r.get('measurement',{}).items()])
    table('待确认',[{'问题':v} for v in r.get('questions',[])])
    table('方法依据',[{'项目':k,'内容':v} for k,v in basis_rows(r)])
    for k,v in r['tables'].items():table(TABLE[k],v)
    if r['comparison']:table('文件对照',r['comparison']['fields'])
    table('参数设置',[{'字段':k,'内容':v} for k,v in r['settings'].items()])
    table('原始列',[{'变量':k,'来源':v} for k,v in r['columns'].items()])
    if '方法依据' in book.sheetnames:book['方法依据'].column_dimensions['A'].width=34
    book.save(folder/'analysis.xlsx')

def save(r,d,folder):
    dump(folder/'result.json',r)
    fields=[k for k in LABELS if k in d.a]
    if d.cell_voltage_only and 'E' in fields:fields.remove('E')
    with (folder/'series.csv').open('w',newline='',encoding='utf-8-sig') as file:
        w=csv.writer(file);w.writerow(['row']+[LABELS[k] for k in fields])
        for i,v in enumerate(zip(*(d.a[k] for k in fields)),r['offset']+1):
            w.writerow([i]+[x if np.isfinite(x) else '' for x in v])
    if r['status'] not in ('blocked','needs_input','inspected'):render(r,d,folder)
    excel(r,folder)
    esc=lambda x:html.escape(show(x));cls=r['classification']
    content='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>电化学分析</title><style>
    body{font:15px/1.65 "Segoe UI","Microsoft YaHei",sans-serif;color:#193650;max-width:1130px;margin:auto;padding:35px 5%}
    header{border-top:5px solid #08786e;padding-top:20px}small{color:#08786e;letter-spacing:1px}h1{font-size:29px;overflow-wrap:anywhere}h2{font-size:18px;margin:26px 0 12px}
    p{margin:8px 0}article{padding:10px 18px;background:#f1f7f8}div{overflow:auto;max-height:430px}table{border-collapse:collapse;font-variant-numeric:tabular-nums;width:100%;font-size:13px;white-space:nowrap}th,td{text-align:left;padding:9px 13px;border-bottom:1px solid #dae4e7}
    th{position:sticky;top:0;background:#163652;color:white}img{width:100%}footer{font-size:12px;color:#526477;overflow-wrap:anywhere;margin-top:24px}summary{cursor:pointer}pre{white-space:pre-wrap}</style>'''
    content+=f"<header><small>{esc(r.get('measurement',{}).get('device',{}).get('format','Electrochemistry'))}　 /　 {esc(cls['instrument'])}　 /　 {esc(STATUS[r['status']])}</small><h1>{esc(cls['method'])}　{esc(r['name'])}</h1></header>"
    link=r.get('link',{});content+=f"<p>{r['n']:,} 个数据点　 ·　{esc(r['layout'])}　 ·　{esc(DB.get(link.get('status'),'本地分析'))}　{esc(link.get('cell',{}).get('id',''))}</p>"
    content+='<article>'+''.join('<p>'+esc(q)+'</p>' for q in cls['evidence']+r['notes'])+'</article>'
    if r.get('questions'):content+='<article>'+''.join('<p>'+esc(q)+'</p>' for q in r['questions'])+'</article>'
    content+='<details><summary>文件原始测试信息</summary><pre>'+esc(json.dumps(r.get('measurement',{}),ensure_ascii=False,indent=2))+'</pre></details>'
    if (folder/'plot.png').is_file():content+='<img alt="分析曲线" src="data:image/png;base64,'+base64.b64encode((folder/'plot.png').read_bytes()).decode()+'">'
    if basis_rows(r):
        content+='<section style="overflow-wrap:anywhere"><h2>方法依据</h2>'
        for label,value in basis_rows(r):
            content+=f'<p><b>{esc(label)}</b>　{esc(value)}</p>'
        content+='</section>'
    tabs=sorted(r['tables'].items(),key=lambda item:item[0]!='decisions')
    if r.get('comparison'):tabs.insert(0,('文件对照 '+r['comparison']['status'],r['comparison']['fields']))
    for k,rows in tabs:
        if not rows:continue
        fields=keys(rows)
        content+=f"<h2>{esc(TABLE.get(k,k))}　<small>{len(rows)} 条</small></h2><div><table><thead><tr>"+''.join('<th>'+esc(x)+'</th>' for x in fields)+'</tr></thead><tbody>'
        for row in rows[:150]:content+='<tr>'+''.join('<td>'+esc(row.get(x))+'</td>' for x in fields)+'</tr>'
        content+='</tbody></table></div>'
        if len(rows)>150:content+='<p>预览前 150 条。完整数据见 result.json。</p>'
    content+='<details><summary>计算设置与列来源</summary><pre>'+esc(json.dumps([r['settings'],r['columns']],ensure_ascii=False,indent=2))+'</pre></details>'
    content+='<footer>输入 SHA256　'+esc(r['sha256'])+'　·　分析版本 '+esc(r['version'])+'　·　'+esc(r.get('run_id'))+'</footer></html>'
    (folder/'report.html').write_text(content,encoding='utf-8')
