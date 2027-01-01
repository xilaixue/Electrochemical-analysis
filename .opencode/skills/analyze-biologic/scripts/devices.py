"""File-level device identification. Never infer the manufacturer from an electrode or sample ID."""
from __future__ import annotations
from io import BytesIO
from pathlib import Path
import csv, re, unicodedata, zipfile, datetime as dt
import numpy as np

BIO='BioLogic'
PAR='Princeton Applied Research'
GAM='Gamry'
CHI='CH Instruments'
AUTO='Metrohm Autolab'
ZAH='Zahner'
NEW='Neware'
LAND='LAND'
UNKNOWN='Unknown'
SUPPORTED=('.mpr','.mpt','.par','.dta','.ism','.txt','.csv','.tsv','.xlsx','.z',
           '.ndax','.nda','.cld','.cex','.nox','.ocw','.isw','.bin','.xls')
GUIDE='请导出逐点时间、电压和电流，或频率、阻抗实部及带正负号的虚部，保留单位。'
GRAPH='请在 VersaStudio Graph View 导出校准后的频率、Zre、Zim 及单位，再提交独立的 CSV 或 TXT。'
PATTERNS={
 BIO:r'\b(?:Bio[- ]?Logic|EC[- ]?Lab|VMP-?\d{1,3}|VSP(?:-?\d{1,3})?|SP-\d{2,3})\b',
 PAR:r'\b(?:Princeton Applied Research|VersaStudio|VersaSTAT\s*\d*[A-Z]*|PARSTAT\s*\d*[A-Z]*|PARSTAT\s*MC|PAR[- ]?\d{3,4}[A-Z]?)\b',
 GAM:r'\b(?:Gamry|REF(?:600|3000|620)|Reference\s*(?:600|3000|620)\+?|Interface\s*(?:1000|1010|5000)[A-Z]*)\b',
 CHI:r'\b(?:CH\s*Instruments?|CHI\s*\d{3,4}[A-Z]?)\b|上海辰华|辰华仪器',
 AUTO:r'\b(?:Metrohm\s+Autolab|Autolab|PGSTAT\s*\d+[A-Z]*|NOVA\s+\d+\.\d+)\b',
 ZAH:r'\b(?:Zahner|Zennium(?:\s+(?:pro|X|XC|E|LT|PP))?|Thales\s+(?:XT|software))\b',
 NEW:r'\b(?:Neware|BTS(?:DA|Client|\s*[6789]\.\d+)|CT-\d{4,}[A-Z]+|CT-\d{4,}[A-Z]*-\d+)\b|新威(?:尔)?',
 LAND:r'\b(?:LAND(?:T)?(?:\s+Instruments?)?|LANDTest|CT(?:2001|3001|4008|6001)[A-Z]*)\b|蓝电|蓝电电子'}
MODELS={
 BIO:r'\b(?:VMP|VSP|SP|MPG|BCS|HCP|VCP)(?:[- ]?\d{1,4})?\b',
 PAR:r'\b(?:VersaSTAT\s*(?:3F?|4|MC|LC)|PARSTAT\s*(?:MC|\d{3,4}[A-Z]*)|PAR[- ]?\d{3,4}[A-Z]?)\b',
 GAM:r'\b(?:REF(?:ERENCE)?\s*\d{3,4}|INTERFACE\s*\d{3,4}[A-Z]*|IFC\d{3,4}[A-Z]*|PCI4|G300|G750)\+?(?!\w)',
 CHI:r'\bCHI\s*\d{3,4}[A-Z]?\b', AUTO:r'\b(?:[μµ]?)PGSTAT\s*\d{1,4}[A-Z]*\b',
 ZAH:r'\b(?:ZENNIUM(?:[ -]+(?:pro|X|XC|E|LT|PP))?|IM6(?:EX)?|IM7)\b',
 NEW:r'\bCT-\d{4,}[A-Z]*(?:-[0-9A-Za-z.]+){0,3}\b',LAND:r'\bCT(?:2001|3001|4008|6001)[A-Z]*\b'}

def identify(meta,fmt,known=None,model_text=None,candidate=None):
    # Only structured instrument fields, known application headers and short title lines are evidence.
    lines=[]
    for line in meta[:150]:
        line=str(line).strip().strip('"')
        if not line or len(line)>190 or re.match(r'(?i)(file|note|comment|path|user|sample|operator|electrode|cell|备注|样品|文件|电芯)',line):continue
        if re.match(r'(?i)^(?:instrument|model|device|workstation|manufacturer|型号|设备|仪器|software|program|vendor|厂商|potentiostat|pstat\b|application|name\s*=)',line) or not re.search(r'[:=,;\t/\\]',line):
            lines.append(line)
    evidence='\n'.join(lines)
    hits=[k for k,p in PATTERNS.items() if re.search(p,evidence,re.I)]
    if known and known not in hits:hits.append(known)
    if len(hits)>1:raise ValueError('头部包含冲突的仪器厂商，请分文件导出并核实来源')
    vendor=known or (hits[0] if hits else UNKNOWN)
    models=[]
    if vendor in MODELS:
        for m in re.finditer(MODELS[vendor],model_text if model_text is not None else evidence,re.I):
            value=' '.join(m.group(0).split())
            if value.lower()=='sp':continue
            if value.upper() not in [x.upper() for x in models]:models.append(value)
    if len(models)>1:raise ValueError('记录包含多个型号，请按设备分开导出')
    return dict(vendor=vendor,model=next(iter(models),None),format=fmt,
                evidence='format_signature' if known else 'header' if hits else 'layout_only',
                candidate=candidate if not hits else None,capability='read')

def attach(d,dev):
    d.meta['device']=dev
    if dev['vendor']==UNKNOWN:d.notes.append('设备来源未确认，按已识别的列与单位读取，不推测仪器型号。')
    return d

def bio(d,raw):
    if raw.startswith(b'BIO-LOGIC MODULAR FILE'):
        return attach(d,identify([],'EC-Lab MPR',BIO))
    head=decode(raw[:65536]).splitlines()[:220]
    meta=[]
    for line in head:
        if 'time/s' in line.lower() or 'freq/hz' in line.lower():break
        if re.match(r'(?i)^\s*(?:device|instrument|model|potentiostat|equipment|EC-Lab|biologic|vmp|vsp|sp-)',line):
            meta.append(line)
    return attach(d,identify(meta,'EC-Lab MPT',BIO if any('EC-Lab' in l for l in meta) else None))

def decode(raw):
    if raw.startswith((b'\xff\xfe',b'\xfe\xff')):return raw.decode('utf-16')
    if b'\0' in raw[:4096]:raise ValueError('无法识别的二进制记录。'+GUIDE)
    for enc in ('utf-8-sig','gb18030','cp1252','latin1'):
        try:return raw.decode(enc)
        except UnicodeDecodeError:continue
    raise ValueError('未识别编码')

def restricted(path,vendor,fmt,why,remedy=GUIDE,candidate=None):
    from eclab_io import Data
    dev=identify([],fmt,vendor,candidate=candidate)
    dev.update(capability='identify_only',block_reason=why,remedy=remedy)
    return attach(Data(path,'','unknown',0,{}, {},layout=fmt),dev)

def safe_zip(raw):
    with zipfile.ZipFile(BytesIO(raw)) as z:
        parts=z.infolist()
        if len(parts)>2048 or sum(p.file_size for p in parts)>256*1024**2 or any(p.flag_bits&1 for p in parts):
            raise ValueError('容器加密、条目过多或解压后过大，请另存较小的 CSV')
        return {e.filename.lower() for e in parts}

def read_ism(path,raw):
    from eclab_io import Data
    if len(raw)<12 or raw[:6]!=bytes.fromhex('0000fffffffe'):
        return restricted(path,None,'ISM','未确认此 ISM 布局',candidate=ZAH)
    n=int.from_bytes(raw[6:12],'big')+1
    if n>2_000_000 or len(raw)<12+34*n:raise ValueError('Zahner ISM 数据点数与文件长度不一致')
    f,m,p,ts=np.frombuffer(raw,'>f8',4*n,offset=12).reshape(4,n).astype(float)
    quality=np.frombuffer(raw,'>i2',n,offset=12+32*n)
    if not np.isfinite([f,m,p]).all() or min(f)<=0 or min(m)<0 or np.max(abs(p))>2*np.pi:raise ValueError('ISM 频率、模值或弧度列无效')
    a=dict(f=f,mag=m,phase=np.rad2deg(p),err=(quality<=0).astype(float))
    d=Data(path,'','EIS',n,a,dict(f='ISM Hz',mag='ISM ohm',phase='ISM rad to deg',err='ISM significance <= 0'),layout='Zahner ISM')
    dev=identify([],'ISM',ZAH);dev['significance_min']=int(quality.min())
    return attach(d,dev)

def norm(value):
    s=unicodedata.normalize('NFKC',str(value)).strip().replace('−','-').replace('′',"'").replace('″',"'"+ "'")
    s=s.replace('"',"''").replace('Ω','Ω').replace('Ω','ohm').replace('µ','u').replace('μ','u')
    s=re.sub(r'[\s_\[\](){}:：/·]','',s)
    if re.search(r'M(?:ohms?|OHMS?)$',s):return 'unsupported_megaohm'
    return s.lower().replace('ohms','ohm').replace('seconds','s').replace('second','s').replace('secs','s').replace('sec','s')

def field(value,profile=''):
    s=norm(value)
    if profile=='par':
        if s in ('zreal','zimag'):return ('zr' if s=='zreal' else 'zi',1)
        if s=='segment#':return ('Ns',1)
    if s in ('cycle','cycleno','cyclenumber','cycleindex','cycleid','循环序号','循环号','循环索引','循环次数','循环序号次','循环'):return ('cyc',1)
    if s in ('stepno','stepindex','stepid','工步序号','工步号','工步索引','segment#','ns'):return ('Ns',1)
    if s in ('totaltime','总时间','累计时间','测试时间','totaltimehhmmss','总时间hhmmss','总时间hhmmss.sss','totaltimehhmmss.sss'):return ('t','clock')
    if s in ('temperature°c','temperaturec','temp°c','温度°c','温度c'):return ('T',1)
    if s in ('phase°','phase°deg','phasedeg','zphzdeg','phasedegree','zphasedeg','phasezdeg','相位°'):return ('phase',1)
    if s=='phaserad':return ('phase',180/np.pi)
    dimensions=[
        ('t',('t','time','elapsedtime','totaltime','testtime','总时间','时间','测试时间','累计时间','相对总时间'),{'s':1,'ms':.001,'h':3600,'min':60}),
        ('ts',('steptime','工步时间'),{'s':1,'ms':.001,'h':3600}),
        ('I',('i','im','current','idc','we1.current','电流','电流值','<i>'),{'a':1e3,'ma':1,'ua':1e-3,'na':1e-6}),
        ('E',('e','vf','potential','ewe','vdc','voltage','we1.potential','电压','电位','工作电极电位','电压值'),{'v':1,'mv':.001}),
        ('Ecell',('ecell','cellvoltage','电池电压'),{'v':1,'mv':.001}),
        ('ctlV',('eapplied','appliede','appliedpotential'),{'v':1,'mv':.001}),
        ('f',('freq','frequency','f','频率'),{'hz':1,'khz':1000,'mhz':.001}),
        ('zr',('zreal','rez','zre',"z'",'realz','zrealpart',"z're",'we1.zreal','阻抗实部'),{}),
        ('zi',('zimag','imz','zim','zimg',"z''",'imagz','zimaginary','we1.zimaginary','阻抗虚部'),{}),
        ('nzi',('-zimag','-imz','-zim','-zimg',"-z''",'-阻抗虚部'),{}),
        ('mag',('|z|','zmod','z','modz','impedance'),{})]
    for key,aliases,units in dimensions:
        for unit,factor in (units or {'ohm':1,'mohm':.001,'kohm':1000}).items():
            if s.endswith(unit) and s[:-len(unit)] in aliases:
                if key=='f' and unit=='mhz' and 'MHz' in str(value):factor=1e6
                return key,factor
    return None

def schema(header,profile=''):
    cols={}
    for j,v in enumerate(header):
        mapping=field(v,profile)
        if not mapping:continue
        key,scale=mapping
        if key=='t' and key in cols:
            primary=lambda s:norm(s).startswith(('total','testtime','elapsedtime','总时间','累计时间','测试时间'))
            before=primary(header[cols[key][0]])
            if before!=primary(v):
                if before:continue
                cols.pop(key)
        if key in cols:raise ValueError('多个同类列，请只导出一套带单位的 '+key)
        cols[key]=(j,scale)
    return cols

def usable(cols):
    return ('f' in cols and (('zr' in cols and ('zi' in cols or 'nzi' in cols)) or {'mag','phase'}<=cols.keys())
            or 't' in cols and ('E' in cols or 'Ecell' in cols))

def number(value,scale,is_time):
    if not is_time and (isinstance(value,(dt.timedelta,dt.time,dt.datetime)) or ':' in str(value)):
        raise ValueError('仅时间列接收时分秒')
    if isinstance(value,dt.timedelta):return value.total_seconds()
    if isinstance(value,dt.time):return value.hour*3600+value.minute*60+value.second+value.microsecond/1e6
    if isinstance(value,dt.datetime):return (value-dt.datetime(1970,1,1)).total_seconds()
    s=str(value).strip().replace('−','-')
    if s in ('','--','---','None','nan','NaN','N/A'):return np.nan
    if (scale=='clock' or scale==1) and ':' in s:
        m=re.fullmatch(r'(?:(\d+)\s*(?:d|天|\.)?\s+)?(\d{1,6}):([0-5]\d):([0-5]\d(?:\.\d+)?)',s,re.I)
        if not m:raise ValueError('时间格式不明确')
        return int(m[1] or 0)*86400+int(m[2])*3600+int(m[3])*60+float(m[4])
    if scale=='clock':raise ValueError('纯数值时间必须注明单位')
    v=float(s.replace(',','.'))*scale
    if not np.isfinite(v):raise ValueError('非有限数值')
    return v

def method(meta,dev,columns):
    if 'f' in columns and np.any(columns['f']>0):return 'EIS'
    if dev['vendor'] in (LAND,NEW) and 'I' in columns:return 'GCPL'
    if 'cyc' in columns and 'I' in columns and 'Ecell' in columns:return 'GCPL'
    # Only short method names and protocol labels may select an experiment.
    text='\n'.join(x for x in meta if len(x)<120 and (
        re.match(r'(?i)^\s*(?:method|technique|protocol|title|tag|action|测试方法|测试技术)\b',x)
        or (not re.search(r'[:=,;\t/\\]',x) and not re.match(r'(?i)^\s*(?:file|sample|notes?|comment|user|operator|cell|path|电芯|样品|备注)',x))))
    for pattern,key in [(r'\b(?:GITT|PITT|HPPC|GCPL|OCV|LSV|CV|CA|CP)\b',None),
        ('cyclic voltammetry|循环伏安','CV'),('linear sweep','LSV'),('chronoamperometry','CA'),
        ('chronopotentiometry','CP'),('open circuit','OCV'),('galvanostatic cycling|充放电循环','GCPL')]:
        hit=re.search(pattern,text,re.I)
        if hit:return key or hit[0].upper()
    return 'unknown'

def build(path,dev,header,rows,meta,profile=''):
    from eclab_io import Data
    cols=schema(header,profile)
    if not usable(cols):raise ValueError('无可用的带单位列。'+GUIDE)
    vals={k:[] for k in cols};origin={k:str(header[j])[:90] for k,(j,_) in cols.items()}
    scales={k:sc for k,(_,sc) in cols.items()}
    for line,row in enumerate(rows,1):
        if not any(str(s or '').strip() or s==0 for s in row):continue
        for k,(j,factor) in cols.items():
            try:v=number(row[j],factor,k in ('t','ts'))
            except (IndexError,ValueError,TypeError,OverflowError):
                raise ValueError(f'第 {line} 个数据行的 {origin[k]} 无法解析，请核对分隔符、单位与总时间格式') from None
            vals[k].append(v)
    a={k:np.array(x,dtype=float) for k,x in vals.items()}
    n=len(next(iter(a.values())))
    if not n:raise ValueError('未发现数值行')
    if 'f' in a and not np.any(a['f']>0):
        if not ('t' in a and ('E' in a or 'Ecell' in a)):raise ValueError('没有有效正频率')
        for k in ('zr','zi','nzi','mag','phase','f'):a.pop(k,None)
    if 'f' not in a and 't' in a and (not np.isfinite(a['t']).all() or np.any(np.diff(a['t'])<0)):
        raise ValueError('总时间缺失或倒退，请按通道导出连续总时间，勿使用每步归零的计时。')
    tech=method(meta,dev,a)
    if dev['vendor'] in (LAND,NEW) and 'E' in a and 'Ecell' not in a:
        a['Ecell']=a.pop('E');origin['Ecell']=origin.pop('E');scales['Ecell']=scales.pop('E')
    dev['scale_to_internal']=scales
    d=Data(path,'',tech,n,a,origin,layout=dev['format'])
    if 'f' in a and np.any(a['f']>0):
        if np.any(a['f']<=0):d.notes.append('含非频扫记录，本次阻抗分析只使用正频率。')
        if profile!='par' and any(re.search('(?i)uncalibrated|未校准',s) for s in meta):
            dev.update(capability='inspect_raw_eis',block_reason='导出表标明阻抗未校准。',remedy=GRAPH if dev['vendor']==PAR else '请提供校准后的导出表。')
        elif dev['vendor']==PAR or dev.get('candidate')==PAR:
            if profile=='par':
                dev.update(capability='inspect_raw_eis',block_reason='VersaStudio 原始 PAR 阻抗未校准，禁止定量拟合。',remedy=GRAPH)
            else:dev.update(calibration='confirmation_required')
    return attach(d,dev)

def par_file(path,lines):
    sections=[];current=None
    for line in lines:
        s=line.strip()
        if not s:continue
        h=re.fullmatch(r'<([\w .-]+)>',s)
        if h:
            current=(h[1],{},[]);sections.append(current)
        elif s.startswith('</'):current=None
        elif current:
            if '=' in s:
                k,v=s.split('=',1);current[1][k.strip().lower()]=v.strip()
            elif current[0].lower().startswith('segment'):current[2].append(s)
    names=[];models=[];blocks=[];hdr=None
    for section,values,data in sections:
        if section.lower().startswith('instrument'):
            models.extend(values.get(k,'') for k in ('type','model'))
        if section.lower().startswith('action'):names.append(values.get('name',''))
        if not section.lower().startswith('segment') or not data:continue
        if not values.get('definition'):raise ValueError('PAR Segment 缺 Definition，不猜列序。')
        columns=[s.strip() for s in next(csv.reader([values['definition']]))]
        if hdr is not None and columns!=hdr:raise ValueError('PAR 分段的列定义不同，请分工步导出。')
        hdr=columns;blocks.append(data)
    if not blocks or not ('segment#' in list(map(norm,hdr)) and any(re.search('(?i)versastudio|<instrument',s) for s in lines[:180])):
        raise ValueError('缺 VersaStudio 应用或分段签名，无法确认 PAR 来源。')
    dev=identify([],'VersaStudio PAR',PAR,'\n'.join(models));dev['segments']=len(blocks)
    data=(row for b in blocks for row in csv.reader(b))
    d=build(path,dev,hdr,data,names,'par')
    if d.tech!='EIS' and len(set(x for x in names if x))>1:
        dev.update(capability='inspect_only',block_reason='PAR 包含不同控制方法，不能按单一方法拟合。',remedy='按 Action 分开导出后分析。')
    if d.tech!='EIS' and 'status' in list(map(norm,hdr)):
        d.notes.append('警告：PAR 状态字保留在原文件，请在 VersaStudio 核对量程、过载和工步状态。')
    return d

def gamry(path,lines):
    labels=[]
    for line in lines:
        row=line.split('\t')
        if len(row)>2 and row[0].upper() in ('PSTAT','PSTATSECTION','PSTATMODEL'):labels.append(row[2])
    dev=identify([],'Gamry DTA',GAM,'\n'.join(labels))
    candidates=[]
    for j,s in enumerate(lines[:-2]):
        hit=re.fullmatch(r'(ZCURVE|CURVE\d*)\s+TABLE(?:\s+\d+)?',s.strip(),re.I)
        if hit:candidates.append((j,hit[1].upper()))
    if any(k=='ZCURVE' for _,k in candidates):candidates=[v for v in candidates if v[1]=='ZCURVE']
    if not candidates:raise ValueError('Gamry DTA 缺 CURVE 或 ZCURVE 表')
    data=[];hdr=None
    for j,k in candidates:
        names=lines[j+1].strip().split('\t');units=lines[j+2].strip().split('\t')
        cols=[n+' ('+u+')' for n,u in zip(names,units)]
        if len(cols)!=len(names) or (hdr is not None and hdr!=cols):raise ValueError('Gamry 表头与单位不一致')
        hdr=cols
        for s in lines[j+3:]:
            s=s.strip()
            if not s:continue
            if not re.match(r'^\d+\s',s):break
            data.append(s.split('\t'))
    d=build(path,dev,hdr,data,[s for s in lines[:50] if s.startswith(('TITLE','TAG'))])
    if any('EXPERIMENTABORTED' in s.upper() and re.search(r'\b(?:T|TRUE|1)\b',s,re.I) for s in lines):
        dev.update(block_reason='Gamry 记录标明实验已中止。',remedy='请核对终止原因，重新取得未中止的完整记录。',capability='inspect_only')
    return d

def z60(path,lines):
    j=next((j for j,s in enumerate(lines) if 'Freq' in s and "Z'(a)" in s and "Z''(b)" in s),None)
    if j is None:raise ValueError('无法核对 Z60W 的频率和复阻抗定义。')
    dev=identify(lines[:j],'Z60W export')
    return build(path,dev,['Frequency (Hz)','Ampl','Bias','Time(s)','Zreal (ohm)','Zimag (ohm)'],
                 csv.reader(lines[j+1:]),lines[:j])

def sheets(raw):
    from openpyxl import load_workbook
    safe_zip(raw)
    book=load_workbook(BytesIO(raw),read_only=True,data_only=True,keep_links=False)
    try:
        choices=[];common=[]
        for ws in book.worksheets:
            if ws.sheet_state!='visible':continue
            if ws.max_column and ws.max_column>500:raise ValueError('工作表过宽，请导出指定通道的逐点 CSV。')
            it=ws.iter_rows(values_only=True)
            rows=[]
            for j,row in enumerate(it):
                if j>80:break
                if usable(schema(row)):
                    choices.append((ws,j,rows,row));break
                rows.append(' '.join(str(x) for x in row if x is not None)[:191])
            if str(ws.title).lower() in ('info','设备信息','testinfo','测试信息','device','information'):
                common.extend(rows[:18])
        if len(choices)!=1:raise ValueError('请导出唯一的逐点记录表，去掉多通道、合并统计和公式。')
        ws,j,rows,header=choices[0]
        yield common+rows,header,ws.iter_rows(min_row=j+2,values_only=True)
    finally:book.close()

def tabular(path,meta,hdr,data,fmt):
    dev=identify(meta,fmt)
    keys={norm(x) for x in hdr}
    if dev['vendor']==UNKNOWN and {'potentialv','currenta','elapsedtimes','zreohm','zimohm','|vac|v','|iac|a'}<=keys:
        dev['candidate']=PAR
    if dev['vendor']==UNKNOWN and {'cycleindex','stepindex','totaltime','currenta','voltagev'}<=keys:
        dev['candidate']=NEW
    return build(path,dev,hdr,data,meta)

def read_external(path,raw):
    ext=path.suffix.lower()
    if raw.startswith(b'NEWARE') and raw[6:10].isdigit():
        return restricted(path,NEW,'NDA','已识别新威 NDA，仅解析导出记录。')
    if raw.startswith(b'PK\x03\x04'):
        members=safe_zip(raw)
        if {'testinfo.xml','data.ndc','step.xml'}<=members:
            return restricted(path,NEW,'NDAX','已识别新威 NDAX 容器。请从 BTS 导出逐点记录表。')
        if 'xl/workbook.xml' in members:
            it=sheets(raw)
            try:
                meta,hdr,rows=next(it)
                return tabular(path,meta,hdr,rows,'XLSX')
            finally:it.close()
    if ext=='.ism' or raw[:6]==bytes.fromhex('0000fffffffe'):return read_ism(path,raw)
    binary={'.nda':NEW,'.ndax':NEW,'.cld':LAND,'.cex':LAND,'.nox':AUTO,'.ocw':AUTO,'.isw':ZAH,'.bin':CHI,'.xls':None}
    if ext in binary:
        return restricted(path,None,ext[1:].upper(),'后缀只提示候选格式，未核实设备。',candidate=binary[ext])
    lines=decode(raw).splitlines()
    if not lines:raise ValueError('空记录')
    prefix='\n'.join(lines[:160])
    if re.search(r'(?im)^\s*<Segment\s*\d*\s*>',prefix) or re.search(r'(?i)Name\s*=\s*VersaStudio',prefix) or ext=='.par':
        return par_file(path,lines)
    if lines[0].strip().upper()=='EXPLAIN' or (re.search(r'(?m)^TAG\t',prefix) and 'CURVE\tTABLE' in '\n'.join(lines)):
        return gamry(path,lines)
    if 'Z60W Data File' in lines[0]:return z60(path,lines)
    for j,s in enumerate(lines[:320]):
        for sep in ('\t',';',','):
            if s.count(sep)<1:continue
            header=next(csv.reader([s],delimiter=sep))
            if len(header)>500:continue
            if not usable(schema(header)):continue
            if ext=='.dta' and not re.search('(?i)gamry',prefix):raise ValueError('缺 Gamry DTA 签名。')
            return tabular(path,lines[:j],header,csv.reader(lines[j+1:],delimiter=sep),'TSV' if sep=='\t' else 'CSV')
    raise ValueError('找不到含单位的逐点数据表。'+GUIDE)
