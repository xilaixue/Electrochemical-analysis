"""Version-specific local review. No model action writes to this log."""
from contextlib import closing
import sqlite3
from eclab_io import digest

LABELS={'stop':'暂停定量','ask':'待补充','review':'需复核','screened':'通过数值筛查','inventory':'仅识别'}
HUMAN={'pending':'未复核','accept':'已认可','changes':'要求重算','reject':'已否决','stale':'结果已变化'}

def outcome(r):
    status=r['status']
    decisions=r['tables'].get('decisions',[])
    critical=[x for x in decisions if x['verdict'] in ('withheld','review')]
    first=next(iter(critical or decisions),{})
    reason=first.get('limits','')
    follow=first.get('next_experiment','')
    if status=='blocked':
        grade='stop'
        reason=r.get('block_reason') or (r.get('comparison') or {}).get('issue') or '原文件与导出不一致'
        follow=r.get('remedy') or '核实同次导出、阻抗符号与单位。'
    elif status=='needs_input':
        grade='ask';reason=' / '.join(r.get('questions',[]));follow='在原对话补充缺项。'
    elif status=='inspected':
        grade='stop' if r.get('block_reason') else 'inventory'
        device=r['measurement'].get('device',{})
        reason=r.get('block_reason') or f"{device.get('format','记录')} · {r['n']} 点"
        follow=r.get('remedy') or '核对记录后再分析。'
    elif not decisions or all(x['verdict']=='withheld' for x in decisions):
        grade='stop'
    elif critical or status=='review':
        grade='review'
        if not critical:reason=next((n for n in r.get('notes',[]) if '警告' in n or '错误' in n or '复核' in n),reason)
    else:grade='screened'
    return dict(grade=grade,label=LABELS[grade],reason=reason or '证据不足',next_step=follow,
                flagged=len(critical),total=len(decisions))

def snapshot(store,x):
    sha=digest(store.folder(x)/'result.json')
    history=[];db=store.home/'reviews.sqlite3'
    if db.exists():
        with closing(sqlite3.connect(db)) as con:
            if con.execute("SELECT 1 FROM sqlite_master WHERE name='feedback'").fetchone():
                con.row_factory=sqlite3.Row
                history=[dict(row) for row in con.execute('SELECT * FROM feedback WHERE run_id=? ORDER BY seq',(x,))]
    state=history[-1]['decision'] if history else 'pending'
    if history and history[-1]['result_hash']!=sha:state='stale'
    return dict(status=state,revision=len(history),result_hash=sha,history=history,run_id=x)

def record(store,x,*,reviewer,decision,reason,result_hash,revision):
    from jobs import stamp
    for value,size in ((reviewer,80),(reason,1000)):
        if type(value)!=str or not value.strip() or len(value)>size or any(ord(c)<32 and c not in '\n\t' for c in value):
            raise ValueError('需要有效的复核人及意见')
    if decision not in ('accept','changes','reject') or type(revision)!=int:raise ValueError('复核选择或版本无效')
    r=store.result(x)
    if r.get('kind')=='batch':raise ValueError('请逐份复核')
    state=snapshot(store,x)
    if state['status']=='stale' or result_hash!=state['result_hash']:raise ValueError('结果摘要已变化，请重新核对')
    if decision=='accept' and (r['status'] in ('needs_input','blocked','inspected') or outcome(r)['grade']=='stop'):
        raise ValueError('没有可认可的定量分析，须先补数据或重算')
    with closing(sqlite3.connect(store.home/'reviews.sqlite3',timeout=10)) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('''CREATE TABLE IF NOT EXISTS feedback (
            run_id TEXT,seq INTEGER,reviewer TEXT,decision TEXT,reason TEXT,
            result_hash TEXT,source_hash TEXT,engine TEXT,created TEXT,PRIMARY KEY(run_id,seq))''')
        n=db.execute('SELECT COUNT(*) FROM feedback WHERE run_id=?',(x,)).fetchone()[0]
        if n!=revision:raise ValueError('已有更新的复核意见，请刷新')
        db.execute('INSERT INTO feedback VALUES (?,?,?,?,?,?,?,?,?)',
                   (x,n+1,reviewer.strip(),decision,reason.strip(),result_hash,r['sha256'],r['version'],stamp()))
        db.commit()
    return snapshot(store,x)

def permit_draft(store,x):
    if (store.home/'reviews.sqlite3').exists() and snapshot(store,x)['status'] in ('reject','changes','stale'):
        raise ValueError('复核未通过，当前版本不能入库')

def annotate(store,message,r,quick=False):
    from reply import literal
    from workflow import metric
    info=outcome(r);state=snapshot(store,r['run_id'])
    latest=state['history'][-1] if state['history'] else None
    meta=message['meta']
    meta['screening']=info
    meta['expert']={k:state[k] for k in ('status','revision','result_hash')}
    if latest:meta['expert']['latest']=latest
    if quick and r['status'] not in ('needs_input','blocked'):
        pieces=['**'+('合成数据 · ' if meta.get('synthetic') else '')+literal(meta['method'])+' · '+info['label']+'**',
                literal(metric(r)),literal(info['reason']),literal(info['next_step'])]
        if meta.get('comparison'):pieces.append('MPR / MPT 核对 '+literal(meta['comparison']))
        message['markdown']='\n\n'.join(p for p in pieces if p)
    device=r.get('measurement',{}).get('device')
    if device:
        label=device['vendor'] if device['vendor']!='Unknown' else ('候选 '+device['candidate'] if device.get('candidate') else '厂商未确认')
        device_line=' · '.join([label,device.get('model') or '型号未记录',device['format']])
        message['markdown']='**仪器**　'+literal(device_line)+'\n\n'+message['markdown']
        meta['device']=device
    if latest:
        message['markdown']='**人工复核 · '+HUMAN[state['status']]+'**　'+literal(latest['reviewer'])+'　'+literal(latest['reason'])+'\n\n'+message['markdown']
    elif r.get('parent_id') and snapshot(store,r['parent_id'])['history']:
        message['markdown']='**重算版本尚未复核，原意见仅适用于原结果。**\n\n'+message['markdown']
    return message
