"""Independent files in the authenticated conversation, never linked by batch membership."""
from pathlib import Path
from collections import Counter,defaultdict
import shutil
from analysis_engine import dump,shortname
from expert import outcome,HUMAN,snapshot
from method_basis import VERSION
from reply import table,literal

def metric(r):
    t=r['tables']
    if r['status'] in ('blocked','needs_input','inspected'):return '未执行拟合'
    if t.get('eis'):
        x=t['eis'][0]
        if x.get('model'):return f"共 {len(t['eis'])} 谱，首谱 {x['model']}，R₀ {x['R0_ohm']:.5g} Ω，RMS {x['rms_pct']:.3g}%"
    if r['classification']['method'] in ('GITT','PITT'):
        steps=t.get('pulses',t.get('pitt',[]));good=[x['D_app_cm2_s'] for x in steps if x.get('D_app_cm2_s')]
        return (f'{len(steps)} 段中 {len(good)} 段可估算，表观 D 范围 {min(good):.4g}–{max(good):.4g} cm²/s'
                if good else '当前证据不足以给出扩散系数')
    if t.get('pairs'):return f"{len(t['pairs'])} 对候选峰，首对 ΔEp {t['pairs'][0]['delta_Ep_mV']:.4g} mV"
    if t.get('cycles'):
        valid=[x for x in t['cycles'] if 'retention_pct' in x]
        if valid:return f"有效循环 {len(valid)}/{len(t['cycles'])}，末个有效圈 CE {valid[-1]['CE_pct']:.4g}%，容量保持率 {valid[-1]['retention_pct']:.4g}%"
    return next((v['evidence'] for v in t.get('decisions',[])),'仅保留记录')

def match_pairs(sources,store):
    siblings=defaultdict(list)
    for j,item in enumerate(sources):
        if item['kind']=='local' and not item.get('reference'):p=Path(item['path'])
        elif item['kind']=='upload' and not item.get('reference_upload_id'):
            try:p=Path(store.fetch_upload(item['upload_id'])[1])
            except (ValueError,OSError,KeyError):continue
        else:continue
        siblings[(item['kind'],str(p.parent),p.stem.casefold())].append((j,p.suffix.lower()))
    paired={};skip=set()
    for group in siblings.values():
        if len(group)!=2:continue
        paths={s:i for i,s in group}
        if set(paths)=={'.mpr','.mpt'}:
            a,b=paths['.mpr'],paths['.mpt'];v=sources[b]
            paired[a]={'reference':v['path']} if 'path' in v else {'reference_upload_id':v['upload_id']}
            skip.add(b)
    return [{**v,**paired.get(i,{})} for i,v in enumerate(sources) if i not in skip]

def spreadsheet(p,rows):
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill,Alignment
    from openpyxl.utils import get_column_letter
    wb=Workbook();ws=wb.active;ws.title='逐文件结果';ws.freeze_panes='C2'
    cols=[('index','序号',8),('name','来源',32),('vendor','仪器厂商',29),('model','仪器型号',23),
          ('format','格式',22),('method','表征',14),('label','筛查',17),('metric','关键指标',54),('reason','限制及异常',48),
          ('next_step','下一步',48),('run_id','结果编号',31),('sha256','源文件 SHA256',70),('paired','对照',12),
          ('duplicate_of','相同内容序号',16),('candidate','厂商候选（未确认）',27),('capability','可用范围',24)]
    for j,(k,title,width) in enumerate(cols,1):
        ws.column_dimensions[get_column_letter(j)].width=width
        h=ws.cell(1,j,title);h.fill=PatternFill('solid',fgColor='123C52');h.font=Font(bold=True,color='FFFFFF')
        for i,r in enumerate(rows,2):
            value=r.get(k)
            if isinstance(value,str):value=''.join(s for s in value if ord(s)>=32)
            z=ws.cell(i,j,value)
            if isinstance(value,str):z.data_type='s'
            z.alignment=Alignment(vertical='center',wrap_text=True)
            if k=='label':z.fill=PatternFill('solid',fgColor={'screened':'DCF3EC','review':'FFF1CA','inventory':'D8EAF9'}.get(r['grade'],'FCE1DB'))
            ws.row_dimensions[i].height=48
    ws.auto_filter.ref=ws.dimensions
    wb.save(p)

def batch(store,items,params=None,cli=False,*,demo=False):
    from jobs import uid,stamp
    from service import public_error
    if not 1<=len(items)<=128:raise ValueError('每批请提供 1 到 128 个输入')
    if any((params or {}).get(k) for k in ['confirm_calibrated_eis','joint','shared','fixed','confirm_fixed','same_cell','confirm_titration','planar_confirmed','length_um','sample_context','profile_id','segments']):
        raise ValueError('批量初筛不共享身份、几何、滴定确认或固定参数，请在单份结果上复核。')
    rows=[];seen={};items=match_pairs(items,store)
    for i,s in enumerate(items,1):
        if (s.get('kind')=='synthetic')!=demo:raise ValueError('演示和实测文件不能混用')
        row={'index':i,'name':shortname(Path(s.get('path') or s.get('sample') or f'输入 {i}').name)}
        try:
            if s.get('kind')=='rejected':
                row['name']=shortname(s['name'])
                raise ValueError(s['problem'])
            if s.get('upload_id'):row['name']=shortname(store.fetch_upload(s['upload_id'])[1])
            r=store.run(dict(source=s,settings=params or {}),cli=cli)
            eq=r['measurement'].get('device',{})
            row.update(name=r['name'],run_id=r['run_id'],method=r['classification']['method'],status=r['status'],
                       vendor=eq.get('vendor','Unknown'),model=eq.get('model'),format=eq.get('format'),
                       capability=eq.get('capability'),candidate=eq.get('candidate'),metric=metric(r),
                       sha256=r['sha256'],paired=(r.get('comparison') or {}).get('status'),**outcome(r))
            prev=seen.setdefault(r['sha256'],i)
            if prev!=i:row.update(duplicate_of=prev,grade='review' if row['grade']=='screened' else row['grade'],
                label='重复输入 · '+row['label'],reason=f"与第 {prev} 份源文件相同。"+row['reason'])
        except Exception as exc:
            row.update(status='failed',grade='error',label='读取或分析失败',reason=public_error(exc),next_step='核对格式、列名与单位，单独重试该文件。')
        rows.append(row)
    x=uid();tmp=store.home/'temp'/x;tmp.mkdir()
    try:
        result=dict(run_id=x,kind='batch',version=VERSION,created_at=stamp(),source_kind='synthetic' if demo else 'batch',
                    name='独立批量分析',classification={'method':'BATCH'},settings={'plot_segment':None},columns={},
                    status='ready' if all(v['grade'] in ('screened','inventory') for v in rows) else 'review',
                    counts=dict(Counter(v['grade'] for v in rows)),tables={'batch':rows},artifacts=['result.json','analysis.xlsx'])
        dump(tmp/'result.json',result);spreadsheet(tmp/'analysis.xlsx',rows)
        tmp.rename(store.folder(x))
        return result
    finally:shutil.rmtree(tmp,ignore_errors=True)

def report(store,result,queue=False):
    rows=[dict(row,expert=snapshot(store,row['run_id'])['status'] if row.get('run_id') else None)
          for row in result['tables']['batch']]
    manual=sum(x['expert'] in ('changes','reject','stale') for x in rows)
    bad=sum(x['grade']=='error' for x in rows)
    pending=[x for x in rows if x['expert'] in ('changes','reject','stale') or
             (x['expert']!='accept' and x['grade'] not in ('screened','inventory'))]
    display=pending if queue else rows
    text=('**合成数据 · ' if result['source_kind']=='synthetic' else '**')+'独立分析**　'
    text+=f'共 {len(rows)} 份，{bad} 份失败，{len(pending)} 份需处理（含失败），其中 {manual} 份有人工异议。'
    if display:
        text+='\n\n'+table(['序号','文件','仪器','表征','筛查','摘要','复核'],[
           (v['index'],v['name'],' · '.join(filter(None,[v.get('vendor'),v.get('model')])),v.get('method'),v['label'],v.get('metric') if v['grade']=='screened' else v['reason'],HUMAN.get(v['expert'],'—'))
           for v in display[:12]])
        if len(display)>12:text+='\n\n显示前 12 份，完整初筛清单见 Excel。'
    if pending:text+='\n\n**建议先处理第 '+str(pending[0]['index'])+' 份**　'+literal(pending[0].get('next_step'))
    return dict(type='batch',markdown=text,meta=dict(run_id=result['run_id'],method='BATCH',status=result['status'],
        synthetic=result['source_kind']=='synthetic',counts=result['counts'],pending=[x['index'] for x in pending],
        items=[{k:v.get(k) for k in ('index','name','vendor','model','capability','method','grade','run_id','expert')} for v in rows]),
        artifacts=[dict(name=n,role='file') for n in result['artifacts']])

def select(store,x,index):
    r=store.result(x)
    if r.get('kind')!='batch' or type(index)!=int or not 1<=index<=len(r['tables']['batch']):raise ValueError('请核对批次和文件序号')
    row=r['tables']['batch'][index-1]
    if not row.get('run_id'):raise ValueError('该项没有成功创建结果，请重新提交文件')
    return row['run_id']
