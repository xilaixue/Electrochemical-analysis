"""Read-only, strict EC-Lab data adapter. Keep raw row order and engineering units."""
from __future__ import annotations
from pathlib import Path
import hashlib, re, struct
from dataclasses import dataclass, field
import numpy as np
from measurement import read_settings

TECH = {4:'GCPL',6:'CV',11:'OCV',22:'MP',24:'CA',25:'CP',28:'WAIT',
        29:'PEIS',30:'GEIS',36:'CPW',48:'CV',50:'ZIR',51:'CVA',108:'LSV',
        117:'coV',118:'coC',119:'GCPL',127:'MB',136:'BCD'}
# EC-Lab binary field ids, not text-column positions. Reject unknown widths.
FLAGS = {1:('mode',3),2:('ox',4),3:('err',8),21:('change',16),31:('ns_change',32),65:('count_inc',128)}
TYPES = {}
for fmt, ids in {
 '<f8': [4,7,11,13,23,24,74,110,112,115,116,123,124,125,126,182,211,438,467,498,499,500,501,502],
 '<u2':[39,131], '<u4':[212,213,468,469], 'u1':[253,509],
 '<f4':[5,6,8,9,15,16,17,18,19,20,26,27,32,33,34,35,36,37,38,45,46,69,70,75,76,77,78,
        96,98,99,100,101,105,106,135,136,163,166,167,168,169,172,173,174,175,176,177,178,179,
        185,206,215,*range(217,226),*range(230,250),271,272,301,302,331,332,361,362,391,392,
        422,423,424,425,426,430,431,432,433,434,435,441,462,471,*range(473,482),*range(486,498),504,505]
}.items():
    TYPES.update({k:fmt for k in ids})
NAMES={4:'t',5:'ctl',6:'E',7:'dq',8:'I',9:'Ece',11:'Iavg',13:'Q',19:'ctlV',20:'ctlI',
       23:'dq',24:'cyc',27:'Ecell',32:'f',33:'acV',34:'acI',35:'phase',36:'mag',37:'zr',38:'nzi',39:'range',
       76:'Iavg',77:'Eavg',98:'ce_phase',99:'ce_mag',100:'ce_zr',101:'ce_nzi',131:'Ns',
       174:'Eavg',178:'Qc',179:'dqc',182:'ts',185:'Ece',206:'T',212:'half',213:'zc',
       217:'THD_E',218:'THD_I',430:'cell_phase',431:'cell_mag',432:'cell_zr',433:'cell_nzi',
       434:'Qc',435:'dqc',438:'ts',462:'T',468:'half',469:'zc',471:'Ece',473:'THD_E',
       474:'THD_I',500:'ts'}
LABELS={'t':'time_s','ts':'step_s','E':'Ewe_V','Ecell':'Ecell_V','I':'I_mA','dq':'dq_mAh','f':'f_Hz','zr':'Re_Ohm',
        'zi':'Im_Ohm','Ns':'Ns','cyc':'cycle','T':'temperature_C','mode':'mode','err':'error','acV':'abs_Ewe_V','acI':'abs_I_A','source_file':'source_file','source_row':'source_row'}
@dataclass
class Data:
    path:Path
    sha:str
    tech:str
    n:int
    a:dict
    origin:dict
    notes:list=field(default_factory=list)
    layout:str=''
    meta:dict=field(default_factory=dict)
    @property
    def cell_voltage_only(self):
        return 'files' not in self.meta and 'Ecell' in self.origin and self.origin.get('E')==self.origin['Ecell']

    def slice(self,lo,hi):
        return Data(self.path,self.sha,self.tech,hi-lo,{k:v[lo:hi] for k,v in self.a.items()},
                    dict(self.origin),list(self.notes),self.layout,self.meta)

def digest(path):
    with open(path,'rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def mpr(path,raw):
    if not raw.startswith(b'BIO-LOGIC MODULAR FILE\x1a'):
        raise ValueError('文件签名不是 BioLogic MPR。请确认文件已写完。')
    off=52; parts={}
    while off<len(raw):
        if raw[off:off+6]!=b'MODULE' or len(raw)-off<57:
            raise ValueError(f'MPR 模块头无效或被截断，偏移 {off}')
        name=raw[off+6:off+16].strip(b' \0'); size,v=struct.unpack_from('<II',raw,off+41)
        if size==0xffffffff:
            size,hi,v=struct.unpack_from('<III',raw,off+45)
            if hi!=0: raise ValueError('暂不支持超大 MPR 模块')
            off+=65
        else: off+=57
        if off+size>len(raw): raise ValueError('MPR 模块长度异常，请先停止写入并重新复制')
        if name==b'VMP LOG':parts.setdefault(name,(v,memoryview(raw)[off:off+size]))
        if name in (b'VMP data',b'VMP Set'):
            if name in parts: raise ValueError('发现多个同名数据模块，请从 EC-Lab 分段导出')
            parts[name]=(v,memoryview(raw)[off:off+size])
        off+=size
    if b'VMP data' not in parts: raise ValueError('无 VMP data 模块')
    if b'VMP Set' in parts and not len(parts[b'VMP Set'][1]):raise ValueError('MPR VMP Set 为空')
    techid=parts.get(b'VMP Set',(0,b'\0'))[1][0]
    tech=TECH.get(techid,f'ID_{techid:02X}')
    ver,b=parts[b'VMP data']
    if ver not in [0,2,3,10,11]: raise ValueError(f'未验证的数据版本 {ver}，请导出 MPT')
    r0={0:100,2:405,3:406,10:1007,11:1007}[ver]
    n=struct.unpack_from('<I',b)[0]
    nc=struct.unpack_from('<H',b,4)[0] if ver>=10 else b[4]
    ip=6 if ver>=10 else 5
    if not n or not nc or ip+nc*(1 if ver==0 else 2)>r0: raise ValueError('MPR 无点或列头无效')
    ids=list(struct.unpack_from('<'+str(nc)+('B' if ver==0 else 'H'),b,ip))
    fields=[]; flags=[]; use={}
    for j,k in enumerate(ids):
        if k in FLAGS:
            if not flags: fields.append(('flag','u1'))
            flags.append(k); continue
        if k not in TYPES: raise ValueError(f'MPR v{ver} 未识别列 ID {k}，禁止猜测字节宽度。请提供同测试 MPT。')
        col='c'+str(j); fields.append((col,TYPES[k]))
        key=NAMES.get(k)
        if k==174 and (6 in ids or 77 in ids): key=None
        if key:
            if key in use: raise ValueError(f'重复关键列 {key}，请指定通道后导出 MPT')
            use[key]=(col,k)
    dtype=np.dtype(fields)
    if n*dtype.itemsize!=len(b)-r0: raise ValueError(f'MPR v{ver} 记录长度与声明行数不符，停止读取')
    arr=np.frombuffer(b,dtype,count=n,offset=r0)
    a={key:arr[col].astype(float) for key,(col,k) in use.items()}
    origin={key:f'MPR id {k}' for key,(col,k) in use.items()}
    for k in flags:
        key,mask=FLAGS[k]; v=arr['flag']&mask
        a[key]=(v if k==1 else v!=0).astype(float); origin[key]=f'flag {k}'
    return Data(path,'',tech,n,a,origin,meta=read_settings(parts),layout=f'MPR v{ver} · 0x{techid:02X} · {nc} labels')

def text_tech(lines):
    lookup=[('galvano electrochemical impedance','GEIS'),('potentio electrochemical impedance','PEIS'),
        ('galvanostatic intermittent','GITT'),('potentiostatic intermittent','PITT'),
        ('galvanostatic cycling','GCPL'),('modulo bat','MB'),('cyclic voltammetry advanced','CVA'),
        ('cyclic voltammetry','CV'),('linear sweep','LSV'),('chronoamperometry','CA'),
        ('chronopotentiometry','CP'),('open circuit','OCV'),('potentiodynamic','PDP'),
        ('ir compensation','ZIR'),('battery cycling','BCD'),('constant voltage','coV'),('constant current','coC')]
    for s in lines[2:12]:
        s=s.strip().lower()
        for start,value in lookup:
            if s.startswith(start): return value
        if s.upper() in {'GITT','PITT','EIS','HPPC','LSV','CV','CP','CA','OCV','GCPL','CVA','PEIS','GEIS','MB'}: return s.upper()
    return 'unknown'

def norm(s):
    return re.sub(r'\s','',s).lower().replace('ω','ohm').replace('μ','u').replace('µ','u').replace('−','-').replace('·','.')
TEXT={'time/s':'t','t/s':'t','steptime/s':'ts','ewe/v':'E','<ewe>/v':'Eavg','<ewe/v>':'Eavg','<i/ma>':'Iavg','ewe-ece/v':'Ecell','ecell/v':'Ecell',
      'ece/v':'Ece','<ece>/v':'Ece','i/ma':'I','<i>/ma':'Iavg','control/v':'ctlV','control/ma':'ctlI',
      'control/v/ma':'ctl','mode':'mode','ns':'Ns','cyclenumber':'cyc','freq/hz':'f','frequency/hz':'f',
      'ox/red':'ox','error':'err','nschanges':'ns_change','controlchanges':'change','halfcycle':'half','zcycle':'zc',
      '|ewe|/v':'acV','|i|/a':'acI','temperature/°c':'T','dq/ma.h':'dq','dq/mah':'dq','dq/c':'dqc','(q-qo)/ma.h':'Q','(q-qo)/c':'Qc',
      'thdewe/%':'THD_E','thdi/%':'THD_I'}
for pre,tag in [('', 'z'),('ce_','zce'),('cell_','zwe-ce')]:
    for k,name in [('zr','re('+tag+')/ohm'),('zi','im('+tag+')/ohm'),('nzi','-im('+tag+')/ohm'),
                   ('mag','|'+tag+'|/ohm'),('phase','phase('+tag+')/deg')]: TEXT[name]=pre+k
SCALES={'time/ms':('t',.001),'time/h':('t',3600),'time/min':('t',60),'ewe/mv':('E',.001),
        'i/a':('I',1e3),'i/ua':('I',.001),'i/na':('I',1e-6),'<i>/a':('Iavg',1e3),'<i>/ua':('Iavg',.001),
        'freq/khz':('f',1000)}
def mpt(path,raw):
    for enc in ['utf-8-sig','gb18030','cp1252','latin-1']:
        try: lines=raw.decode(enc).splitlines();break
        except UnicodeDecodeError: pass
    if not lines: raise ValueError('空 MPT')
    header=None
    for s in lines[:6]:
        m=re.search(r'Nb\s*header\s*lines\s*:\s*(\d+)',s,re.I)
        if m: header=int(m[1])-1;break
    if header is None:
        header=next((i for i,s in enumerate(lines[:2000]) if sum(norm(f) in TEXT for f in s.split('\t'))>=2),-1)
    if not(0<=header<len(lines)-1): raise ValueError('找不到含单位的 EC-Lab 制表符列名或数据为空')
    cols=lines[header].rstrip('\t ').split('\t'); sel={};origin={}
    for j,txt in enumerate(cols):
        key=norm(txt); name,scale=SCALES.get(key,(TEXT.get(key),1.0))
        if not name: continue
        if name in sel: raise ValueError('单位或列名重复，请重新导出单一通道 '+name)
        sel[name]=(j,scale); origin[name]=txt.strip()
    if not sel: raise ValueError('没有可解析的带单位数据列')
    rows={k:[] for k in sel}
    for ln,s in enumerate(lines[header+1:],header+2):
        if not s.strip(): continue
        parts=s.split('\t')
        if len(parts)<len(cols): raise ValueError(f'MPT 第 {ln} 行字段数不足')
        for k,(j,sc) in sel.items():
            val=parts[j].strip().replace(',','.')
            try: rows[k].append(float(val)*sc if val and val.lower() not in ('---','-','nan','n/a','1.#qnan','1.#ind') else np.nan)
            except ValueError: raise ValueError(f'MPT 第 {ln} 行 {origin[k]} 不是有效数值') from None
    a={k:np.asarray(v) for k,v in rows.items()}
    return Data(path,'',text_tech(lines[:header]),len(next(iter(a.values()))),a,origin,layout=f'MPT {enc} · header {header+1}')

def read(path,channel='we'):
    path=Path(path).resolve()
    import devices
    ext=path.suffix.lower()
    if ext not in devices.SUPPORTED:raise ValueError('未支持格式。'+devices.GUIDE)
    raw=path.read_bytes()
    if not raw:raise ValueError('文件为空')
    if ext=='.mpr' or raw.startswith(b'BIO-LOGIC MODULAR FILE'):
        d=devices.bio(mpr(path,raw),raw)
    elif ext=='.mpt' or raw[:80].lstrip(bytes.fromhex('efbbbf')).startswith(b'EC-Lab ASCII FILE'):
        d=devices.bio(mpt(path,raw),raw)
    else:d=devices.read_external(path,raw)
    d.sha=hashlib.sha256(raw).hexdigest();a=d.a;o=d.origin
    if d.n<1:
        if d.meta.get('device',{}).get('capability')=='identify_only':return d
        raise ValueError('没有数据点')
    def put(key,val,how):
        a[key]=val;o[key]=how
    for k in ['E','I']:
        if k not in a and k+'avg' in a:put(k,a[k+'avg'],o[k+'avg']+' (mean)')
    if 'E' not in a and 'Ecell' in a:
        put('E',a['Ecell'],o['Ecell'])
        d.notes.append('仅有全电池电压列，时域分析使用 Ecell，不能当作独立参比下的工作电极电位。')
    if 'dq' not in a and 'dqc' in a:put('dq',a['dqc']/3.6,'dQ/C ÷ 3.6')
    if 'I' not in a and 'dq' in a and 't' in a:
        dt=np.diff(a['t'],prepend=np.nan)
        vals=np.divide(a['dq']*3600,dt,out=np.full(d.n,np.nan),where=dt>0)
        if 'mode' in a:vals[(a['mode']==3)&(a['dq']==0)]=0
        put('I',vals,'derived dq/dt')
        d.notes.append('缺直接电流，采用 Δq/Δt 区间均值。无有效时间差处保留空值。')
    if channel not in ['we','ce','cell']:raise ValueError('channel 仅支持 we、ce 或 cell')
    pref={'we':'','ce':'ce_','cell':'cell_'}[channel]
    if pref:
        if 'f' not in a or not (pref+'zr' in a or pref+'mag' in a):
            raise ValueError('指定阻抗通道不存在，未替换为工作电极')
        for k in ('zr','zi','nzi','mag','phase'):
            a.pop(k,None);o.pop(k,None)
            if pref+k in a:put(k,a[pref+k],o[pref+k])
    if 'nzi' in a:
        if 'zi' in a and not np.allclose(a['nzi'],-a['zi'],equal_nan=True): raise ValueError('虚部两列符号冲突')
        put('zi',-a['nzi'],'negate '+o['nzi'])
    if 'mag' in a and 'phase' in a:
        z=a['mag']*np.exp(1j*np.deg2rad(a['phase']))
        if 'zr' not in a and 'zi' not in a:
            put('zr',z.real,'|Z| cos(phase)');put('zi',z.imag,'|Z| sin(phase)')
            d.notes.append('由 |Z| 和相角（度）还原复阻抗。')
        elif all(k in a for k in ['zr','zi','f']):
            diff=abs(a['zr']+1j*a['zi']-z)/np.maximum(abs(z),1e-12)
            if np.any((a['f']>0)&(diff>.005)):d.notes.append('警告：模相与实虚部差异超过 0.5%，复核虚部符号、通道和单位。')
    if 'err' in a and np.any(a['err']>0):d.notes.append(f"仪器标记错误 {int((a['err']>0).sum())} 行。")
    return d

def check(d,x):
    info={'source':d.path.name,'reference':x.path.name,'n':d.n,'reference_n':x.n,
          'reference_sha256':x.sha,'fields':[],'status':'PASS'}
    if d.n!=x.n:
        info.update(status='FAIL',issue='总行数不一致，未按最近时间强行对齐');return info
    need={'f','zr','zi'} if 'f' in d.a and np.any(d.a['f']>0) else {'t','E'}
    if 'I' in d.a or 'I' in x.a:need.add('I')
    if d.tech=='MB':need.update(['t','E'])
    miss=need-(d.a.keys()&x.a.keys())
    if miss:info.update(status='PARTIAL',issue='缺少可比列 '+','.join(sorted(miss)))
    for k in ('t','E','Ecell','I','f','zr','zi','Ns','cyc','mode','ts','dq','err'):
        if k not in d.a or k not in x.a:continue
        if k=='E' and any(q.cell_voltage_only for q in (d,x)):
            if 'E' in need and not all(q.cell_voltage_only for q in (d,x)):
                info.update(status='FAIL',issue='电位通道不一致，Ewe 与 Ecell 不可互作对照')
            continue
        u,w=d.a[k],x.a[k]; valid=np.isfinite(u)&np.isfinite(w)
        rt,at=(0,0) if k in ('cyc','mode','Ns','err') else (2e-6,{'t':1e-5,'E':2e-7,'Ecell':2e-7,'I':1e-8,'dq':1e-11,'ts':1e-5}.get(k,1e-8))
        if k in ['t','ts']:rt=1e-10
        derived=k=='I' and d.origin[k].startswith('derived')
        if derived:rt=5e-5
        bad=valid&~np.isclose(u,w,rtol=rt,atol=at)
        absent=int((~valid).sum())
        r={'field':k,'compared':int(valid.sum()),'missing':absent,'mismatch':int(bad.sum()),
           'max_abs':float(np.max(abs(u[valid]-w[valid]))) if valid.any() else None,
           'first_bad_row':int(np.where(bad)[0][0])+1 if bad.any() else None,'rtol':rt,'atol':at,'binary_source':d.origin[k]}
        if bad.any():info['status']='FAIL'
        elif absent and info['status']=='PASS':info['status']='PARTIAL'
        info['fields'].append(r)
    # Keep established numerical pairing counts stable. Check additional physical
    # channels independently when both files contain them, never infer missing data.
    extra=[]
    for key in ('T','acV','acI','zc'):
        if key not in d.a or key not in x.a:continue
        u,w=d.a[key],x.a[key];finite=np.isfinite(u)&np.isfinite(w)
        bad=finite&~np.isclose(u,w,rtol=2e-5,atol=1e-8)
        extra.append(dict(field=key,compared=int(finite.sum()),mismatch=int(bad.sum()),
                          first_bad_row=int(np.flatnonzero(bad)[0])+1 if bad.any() else None))
        if bad.any():info.update(status='FAIL',issue='扩展列不一致 '+key+'，首个差异行 '+str(extra[-1]['first_bad_row']))
        elif not finite.all() and info['status']=='PASS':info.update(status='PARTIAL',issue='扩展列存在缺失值 '+key)
    if extra:info['extra_fields']=extra
    if not info['fields']:info.update(status='FAIL',issue='没有可比列')
    return info
