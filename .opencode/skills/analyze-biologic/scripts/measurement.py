"""Small, allowlisted EC-Lab metadata reader. Never expose raw comments or host paths."""
from datetime import datetime,timedelta
import math, re, struct, unicodedata
import numpy as np

LABELS={'cell_id':('cell_id','cell id','电芯编号','电芯号'),
        'cathode':('cathode','positive electrode','正极'),
        'anode':('anode','negative electrode','负极'),
        'electrolyte':('electrolyte','电解液'),
        'temperature_C':('temperature_c','temperature','温度','测试温度'),
        'soc_pct':('soc','soc_pct')}
def decode(b,off,end):
    if off>=len(b):return ''
    n=b[off]
    if not n or off+1+n>min(end,len(b)):return ''
    raw=bytes(b[off+1:off+1+n])
    for codec in ('utf-8','gb18030','cp1252'):
        try:s=raw.decode(codec).strip()
        except UnicodeDecodeError:continue
        if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]',s):return ''
        return '' if s.casefold() in ('(unspecified)','unspecified','nan','n/a','none','-') else s
    return ''

def read_settings(parts):
    out={};orig={};issues=[]
    def put(k,v,where):
        if v is None or v=='':return
        if k in out and v!=out[k]:
            issues.append(k);return
        out[k]=v;orig[k]=where
    if b'VMP Set' in parts:
        version,b=parts[b'VMP Set']
        put('settings_version',version,'VMP Set')
        if version in (0,10) and len(b)>=0x24c:
            for k,i,j in [('electrode_material',286,448),('electrolyte',448,529),('reference_electrode',533,588)]:
                put(k,decode(b,i,j),f'VMP Set 0x{i:04X}')
            # Units and defaults differ between EC-Lab configurations. Never use these
            # two raw fields to normalise impedance, compute D, or infer a material.
            for k,i in [('area_raw',529),('active_mass_raw',263)]:
                v=struct.unpack_from('<f',b,i)[0]
                if math.isfinite(v) and 1e-12<v<1e10:put(k,v,f'VMP Set 0x{i:04X} (unit unverified)')
            comment=unicodedata.normalize('NFKC',decode(b,7,263))
            for item in re.split(r'[;\r\n]',comment):
                match=re.fullmatch(r'\s*([^:=]+?)\s*[:=]\s*(.{1,100}?)\s*',item)
                if not match:continue
                tag,value=match.groups()
                key=next((k for k,aliases in LABELS.items() if tag.strip().casefold() in aliases),None)
                if not key:continue
                if key in ('temperature_C','soc_pct'):
                    unit=r'(?:°?C)?' if tag.lower()=='temperature_c' else r'°?C'
                    if key=='soc_pct':unit=r'%?' if tag.lower()=='soc_pct' else '%'
                    number=re.fullmatch(r'([-+]?\d+(?:\.\d+)?)\s*'+unit,value,re.I)
                    if not number:continue
                    value=float(number[1])
                    if not ((-273.15<value<1000) if key=='temperature_C' else (0<=value<=100)):continue
                elif key=='cell_id' and not re.fullmatch(r'[\w.()+/-]{1,90}',value):continue
                put(key,value,'VMP Set labelled comment')
    if b'VMP LOG' in parts:
        v,b=parts[b'VMP LOG']
        if v in (0,10) and len(b)>=593:
            days=struct.unpack_from('<d',b,585)[0]
            if 32874<=days<110000:
                put('acquisition_local',(datetime(1899,12,30)+timedelta(days=days)).isoformat(timespec='milliseconds'),'VMP LOG 0x0249 (timezone unspecified)')
            ver=decode(b,951,958)
            if re.fullmatch(r'\d+(?:\.\d+){1,2}',ver):put('ec_lab_version',ver,'VMP LOG 0x03B7')
    for k in issues:out.pop(k,None);orig.pop(k,None)
    return {'values':out,'sources':orig,'conflicts':sorted(set(issues))}

FIELDS={'t':'time_s','E':'Ewe_V','Ecell':'Ecell_V','I':'current_mA','T':'temperature_C','f':'frequency_Hz',
        'cyc':'cycle','Ns':'step','zc':'zcycle','acV':'abs_Ewe_V','acI':'abs_I_A','THD_E':'THD_E_pct','THD_I':'THD_I_pct'}
def summary(d,idx=None):
    stats={}
    for k,label in FIELDS.items():
        if k not in d.a or (k=='E' and d.cell_voltage_only):continue
        x=d.a[k] if idx is None else d.a[k][idx]
        good=np.isfinite(x)
        if k=='f':good &= x>0
        v=x[good]
        if not len(v):continue
        stats[label]=dict(min=float(v.min()),median=float(np.median(v)),max=float(v.max()),count=len(v),source=d.origin.get(k,''))
    return dict(technique=d.tech,measured=stats,**d.meta)
