"""Configured intranet contract. No endpoint discovery or credential persistence."""
from pathlib import Path
from devices import SUPPORTED
import os,json,re,ssl,unicodedata
import urllib.request as U, urllib.parse as P
from urllib.error import URLError
from analysis_engine import obj

DEFAULT_FIELDS=[dict(key='cell_id',label='电芯编号',required=True),dict(key='project',label='项目编号',required=True),
    dict(key='sample_type',label='电池体系',required=True),dict(key='temperature_C',label='温度 (°C)'),
    dict(key='test_id',label='测试记录号'),dict(key='remark',label='备注')]
class IntranetError(Exception):pass
class NoRedirect(U.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise IntranetError('内网接口重定向，未转发认证信息')
def get(x,path,default=None):
    if not path:return x
    for part in path.split('.'):
        if not isinstance(x,dict) or part not in x:return default
        x=x[part]
    return x
def token(v):
    if not isinstance(v,str) or len(v)>220 or re.search(r'[\x00-\x1f]',v):raise ValueError('编号为空、过长或含控制字符')
    return v.strip()
def normalize(x):
    return unicodedata.normalize('NFKC',token(x)).strip()
def match_name(name,dictionary):
    stem=normalize(Path(name).stem)
    ids=set()
    rules=dictionary.get('rules',[])
    aliases=dictionary.get('aliases',{})
    if not isinstance(aliases,dict) or not isinstance(rules,list):raise IntranetError('命名字典结构错误')
    def include(x):
        values=aliases.get(x,[x])
        for v in (values if isinstance(values,list) else [values]):
            if normalize(v):ids.add(normalize(v))
    if stem in aliases:include(stem)
    for rule in rules[:80]:
        # Only the trusted backend dictionary supplies expressions.
        pat=rule.get('pattern','')
        if not (0<len(pat)<=220):raise IntranetError('命名规则长度无效')
        try:
            for m in re.finditer(pat,stem):
                key=m.groupdict().get('id')
                if key:include(key)
        except re.error:raise IntranetError('字典正则无效') from None
    if not ids:include(stem)
    if len(ids)>10:raise IntranetError('命中候选过多，请手动指定编号')
    return sorted(ids)

def inside(path,roots):
    p=Path(path).expanduser().resolve(strict=True)
    if not p.is_file() or p.suffix.lower() not in SUPPORTED or not any(p.is_relative_to(Path(r).resolve(strict=True)) for r in roots if r):
        raise ValueError('请将文件放在服务配置的允许目录，或直接上传 MPR / MPT')
    return p

class Gateway:
    def __init__(self,home):
        self.home=Path(home)
        path=self.home/'settings.json';self.cfg=obj(path) if path.exists() else {}
    @property
    def enabled(self):return self.cfg.get('mapping_confirmed') is True
    @property
    def writable(self):return self.enabled and self.cfg.get('enable_write') is True and bool(self.cfg.get('commit',{}).get('path'))
    def request(self,name,params=None,body=None,idem=None):
        if not self.enabled:raise IntranetError('Archive 未配置，使用本地模式')
        ep=self.cfg.get(name,{})
        base=self.cfg.get('base_url','').rstrip('/');path=ep.get('path','')
        b=P.urlsplit(base)
        if b.scheme!='https' or not b.hostname or b.username or b.password or b.query or b.fragment or not path.startswith('/') or path.startswith('//') or any(s in path for s in ('?','#','..','\\')):
            raise IntranetError('需要受信任的 HTTPS 网关和固定相对路径')
        iswrite=name=='commit'
        if iswrite and (not self.writable or not idem):raise IntranetError('写入未启用或缺少幂等键')
        auth=self.cfg.get('write_auth' if iswrite else 'auth',{})
        headers={'Accept':'application/octet-stream' if name=='download' else 'application/json'}
        if auth.get('mode') in ('header','bearer'):
            val=os.environ.get(auth.get('env',''),'')
            if not val or '\n' in val or '\r' in val:raise IntranetError('请在服务端配置相应凭据')
            if auth['mode']=='bearer':headers['Authorization']='Bearer '+val
            else:
                h=auth.get('header','')
                if not re.fullmatch(r'X-[a-zA-Z0-9_-]+',h):raise IntranetError('自定义请求头应以 X- 开头')
                headers[h]=val
        elif auth.get('mode')!='none' or iswrite:raise IntranetError('鉴权配置缺失或不支持')
        if not self.cfg.get('scope'):raise IntranetError('缺少授权项目范围')
        args={'scope':self.cfg['scope'],**(params or {})}
        names=ep.get('params',{})
        args={names.get(k,k):v for k,v in args.items()}
        url=base+path
        if idem:headers['Idempotency-Key']=idem
        if body is not None or ep.get('method')=='POST':
            if body is None and not ep.get('read_only_post'):raise IntranetError('请确认该 POST 仅供查询')
            raw=json.dumps({**args,**(body or {})},ensure_ascii=False,allow_nan=False).encode()
            headers['Content-Type']='application/json'
        else:url+='?'+P.urlencode(args);raw=None
        ctx=ssl.create_default_context(cafile=self.cfg.get('ca_pem') or None)
        op=U.build_opener(NoRedirect(),U.ProxyHandler({}),U.HTTPSHandler(context=ctx))
        limit=self.cfg.get('max_MB',128)*1024*1024 if name=='download' else 8*1024*1024
        try:
            with op.open(U.Request(url,data=raw,headers=headers),timeout=self.cfg.get('timeout',30)) as response:
                data=response.read(limit+1)
            if len(data)>limit:raise IntranetError('响应超出大小限制')
            if name=='download':return data
            x=json.loads(data)
            if 'success_path' in ep and get(x,ep['success_path'])!=ep.get('success_value'):raise IntranetError('接口业务状态非成功')
            val=get(x,ep.get('rows',ep.get('data','data')))
            if val is None:raise IntranetError('字段映射未命中，请核实接口响应')
            if name in ('cells','files'):
                if not isinstance(val,list):raise IntranetError('查询接口须返回列表')
                if ep.get('total'):
                    if get(x,ep['total'])!=len(val):raise IntranetError('列表不完整，禁止自动关联')
                elif ep.get('complete_list_confirmed') is not True:raise IntranetError('需核实列表完整性')
                val=[{k:get(row,v) for k,v in ep['map'].items()} for row in val]
            return val
        except (URLError,TimeoutError,ValueError,OSError) as exc:raise IntranetError('接口不可用或响应无效，未推断为无记录') from exc
    def dictionary(self):
        d=self.request('dictionary')
        if not isinstance(d,dict) or not d.get('version'):raise IntranetError('字典缺少版本号')
        fields=d.get('fields') or DEFAULT_FIELDS
        if not isinstance(fields,list) or not all(isinstance(x,dict) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,62}',x.get('key','')) and x['key'] not in ['prototype','constructor'] for x in fields):
            raise IntranetError('字典的补录字段无效')
        if not any(x['key']=='cell_id' for x in fields):raise IntranetError('表单缺少电芯主键')
        d['fields']=fields
        return d
    def lookup(self,name,cell_id='',trusted_file=False,*,dictionary=None):
        manual=normalize(cell_id)
        state=dict(status='unconfigured',candidate_ids=[manual] if manual else [],fields=DEFAULT_FIELDS,can_write=False)
        if not self.enabled:return state
        try:
            d=self.dictionary() if dictionary is None else dictionary
            hints=match_name(name,d)
            ids=[manual] if manual else hints
            state.update(candidate_ids=hints,dictionary_version=d['version'],fields=d['fields'])
            if len(ids)>1:
                return {**state,'status':'ambiguous','message':'名称命中多个编号，请核实后手动指定'}
            if not ids:return {**state,'status':'missing'}
            cell=ids[0];state['requested_id']=cell
            rows=self.request('cells',{'id':cell})
            if any(not isinstance(x.get('id'),str) for x in rows):raise IntranetError('电芯编号映射无效')
            exact=[x for x in rows if normalize(x['id'])==cell]
            if len(exact)==1:
                if trusted_file and manual and hints and manual not in hints and hints!=[Path(name).stem]:
                    return {**state,'status':'conflict','message':'文件索引与命名字典冲突，请人工核对'}
                return {**state,'status':'matched','cell':exact[0],'can_write':self.writable}
            if len(exact)>1 or rows:return {**state,'status':'ambiguous','message':'返回重复或非精确匹配，未自动绑定'}
            return {**state,'status':'missing','can_write':self.writable}
        except (IntranetError,ValueError,OSError,KeyError,TypeError) as e:
            return {**state,'status':'unavailable','message':str(e) if isinstance(e,IntranetError) else '字典或查询配置异常，不能判定无记录'}
    def files(self,cell_id):
        cell_id=normalize(cell_id)
        if not cell_id:raise ValueError('需要电芯编号')
        self.dictionary()
        items=self.request('files',{'id':cell_id})
        if any(i.get('cell_id')!=cell_id or not i.get('file_id') or not i.get('name') for i in items):
            raise IntranetError('文件索引缺信息或跨电芯，已停止读取')
        return items
    def fetch(self,cell_id,file_id,folder):
        selection=[r for r in self.files(cell_id) if str(r['file_id'])==token(file_id)]
        if len(selection)!=1:raise IntranetError('请选择唯一文件 ID')
        x=selection[0];suffix=Path(x['name']).suffix.lower()
        if suffix not in SUPPORTED:raise ValueError('未支持该仪器记录格式')
        if x.get('path'):
            p=inside(x['path'],self.cfg.get('nas_roots',[]))
            if p.suffix.lower()!=suffix:raise IntranetError('索引后缀与文件不符')
        else:
            data=self.request('download',{'id':cell_id,'file_id':file_id})
            p=folder/('archive'+suffix);p.write_bytes(data)
        if x.get('sha256'):
            from eclab_io import digest
            if digest(p)!=x['sha256'].lower():raise IntranetError('文件摘要与索引不一致')
        return p,x['name']
