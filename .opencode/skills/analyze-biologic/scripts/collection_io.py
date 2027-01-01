"""Bundle same-cell spectra without flattening their provenance or trusting raw paths."""
from pathlib import Path
import hashlib
import numpy as np
from eclab_io import Data,read,check
from measurement import summary

def combine(records,channel):
    if not 2<=len(records)<=32:raise ValueError('多文件分析请选择 2 到 32 个文件')
    sources=[];parts=[];has_check=False;seen=set()
    aggregate=dict(status='PASS',fields=[],n=0,reference_n=0,comparisons=[])
    for index,entry in enumerate(records,1):
        d=read(entry['source'],channel)
        device=d.meta.get('device',{})
        if device.get('block_reason'):raise ValueError(f"文件 {index} · "+device['block_reason']+device['remedy'])
        if d.sha in seen:raise ValueError('输入含重复数据文件，请移除重复项')
        seen.add(d.sha)
        if entry.get('sha256',d.sha)!=d.sha:raise ValueError('原始文件已改变，请新建任务')
        entry['sha256']=d.sha
        if not {'f','zr','zi'}<=d.a.keys() or not np.any(d.a['f']>0) or d.tech=='ZIR':
            raise ValueError(f'文件 {index} 没有可用的独立 EIS 谱')
        if entry.get('ref'):
            has_check=True
            if d.path.suffix.lower()!='.mpr' or Path(entry['ref']).suffix.lower()!='.mpt':raise ValueError('配对须为 MPR 主文件与 MPT 对照')
            test=check(d,read(entry['ref'],channel))
            if entry.get('ref_sha',test['reference_sha256'])!=test['reference_sha256']:raise ValueError('对照文件已改变，请新建任务')
            entry['ref_sha']=test['reference_sha256']
            aggregate['comparisons'].append(dict(file_index=index,status=test['status'],reference_sha256=entry['ref_sha'],issue=test.get('issue'),extra_fields=test.get('extra_fields',[])))
            aggregate['fields'].extend(dict(**x,file_index=index) for x in test['fields'])
            if test['status']=='FAIL' or aggregate['status']=='PASS':aggregate['status']=test['status']
            if test.get('issue'):aggregate['issue']=f"文件 {index} · "+test['issue']
            aggregate['n']+=d.n;aggregate['reference_n']+=test['reference_n']
        sources.append(dict(name=entry['name'],sha256=d.sha,offset=sum(x.n for x in parts),rows=d.n,
                            checked=bool(entry.get('ref')),layout=d.layout,**summary(d)))
        parts.append(d)
    keys=set.union(*(set(p.a) for p in parts))
    a={k:np.concatenate([p.a[k] if k in p.a else np.full(p.n,0. if k=='err' else np.nan) for p in parts]) for k in keys}
    if 'E' in a and any(p.cell_voltage_only for p in parts):
        a['E']=np.concatenate([p.a['E'] if 'E' in p.a and not p.cell_voltage_only else np.full(p.n,np.nan) for p in parts])
    a['source_file']=np.repeat(np.arange(1,len(parts)+1),[v.n for v in parts])
    a['source_row']=np.concatenate([np.arange(1,p.n+1) for p in parts])
    h=hashlib.sha256(''.join(x.sha for x in parts).encode()).hexdigest()
    notes=[f'文件 {i} · '+s for i,d in enumerate(parts,1) for s in d.notes]
    if has_check and len(aggregate['comparisons'])<len(parts) and aggregate['status']=='PASS':
        aggregate.update(status='PARTIAL',issue='仅对提供 MPT 的文件核对')
    return Data(Path('EIS-series'),h,'EIS',len(a['f']),a,{k:'per-file' for k in a},notes,
                'EIS series',dict(files=sources)),aggregate if has_check else None
