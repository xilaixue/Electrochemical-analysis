"""Private per-user work area, immutable analyses, explicit revision and staging."""
import datetime,hashlib,os,secrets,json,threading,shutil,re
from pathlib import Path
from analysis_engine import analyze,brief,validate,DEFAULT,ENUM,dump,obj,shortname
from gateway import Gateway,inside,normalize,IntranetError
from export import save
from eclab_io import digest

FILES=['result.json','plot.png','analysis.xlsx','report.html','series.csv']
def uid():return secrets.token_hex(12)
def ident(v):
    if not isinstance(v,str) or not re.fullmatch('[a-f0-9]{24}',v):raise ValueError('任务编号格式无效')
    return v
def stamp():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def area():
    local=Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.local'/'share')
    return Path(os.environ.get('BIOLOGIC_HOME') or local/'BioLogicLab').resolve()
def change(base,patch):
    if not isinstance(patch,dict):raise ValueError('参数修改必须为对象')
    cfg={**base,**patch}
    if patch.get('segments'):
        cfg['segments']=dict(base.get('segments',{}))
        for k,v in patch['segments'].items():
            cfg['segments'][k]={**cfg['segments'].get(k,{}),**v}
    return validate(cfg)
def difference(old,new):
    report=[]
    for tab in ('eis','pulses','pitt','cottrell','pairs','peaks','steps'):
        tag={'eis':'spectrum','pairs':'cycle','peaks':'branch'}.get(tab,'step')
        before=old['tables'].get(tab,[]);after=new['tables'].get(tab,[])
        for r in after:
            g=[v for v in before if v[tag]==r[tag]]
            if len(g)!=1 or sum(x[tag]==r[tag] for x in after)>1:continue
            for key in ('model','n','excluded','R0_ohm','rms_pct','KK_rms_pct','fit_n','r2','slope','slope_mA_sqrt_s','intercept_mA','D_app_cm2_s','E_peak_V','delta_Ep_mV','Q_mAh','review'):
                if r.get(key)!=g[0].get(key):report.append({'table':tab,tag:r[tag],'key':key,'before':g[0].get(key),'after':r.get(key)})
            if len(report)>100:break
    prev={(r['spectrum'],r['model'],r['parameter']):r['value'] for r in old['tables'].get('parameters',[])}
    for r in new['tables'].get('parameters',[]):
        k=(r['spectrum'],r['model'],r['parameter'])
        if k in prev and prev[k]!=r['value'] and k[2]!='R0_ohm':
            report.append({'table':'parameters','spectrum':k[0],'key':k[2],'before':prev[k],'after':r['value']})
    return report[:100]

class Store:
    def __init__(self,home=None):
        self.home=Path(home or area())
        for s in ('runs','drafts','inbox','uploads','temp'):(self.home/s).mkdir(exist_ok=True,parents=True)
        self.db=Gateway(self.home);self.lock=threading.Lock()
    def folder(self,x):return self.home/'runs'/ident(x)
    def result(self,x):return obj(self.folder(x)/'result.json')
    def info(self,x):return obj(self.folder(x)/'_private.json')
    def upload(self,name,data):
        if not name or Path(name).name!=name or '/' in name or '\\' in name or len(name)>160 or ':' in name:raise ValueError('文件名无效')
        ext=Path(name).suffix.lower()
        if ext not in ('.mpr','.mpt') or not data:raise ValueError('请选择 .mpr 或 .mpt')
        x=uid();folder=self.home/'uploads'/x;folder.mkdir()
        (folder/('source'+ext)).write_bytes(data);dump(folder/'index.json',{'name':name,'ext':ext})
        return dict(upload_id=x,name=name)
    def fetch_upload(self,x):
        p=self.home/'uploads'/ident(x);item=obj(p/'index.json')
        return p/('source'+item['ext']),item['name']
    def source(self,s,folder,cli):
        kind=s.get('kind');ref=None
        if kind=='synthetic':
            # Generate fresh input on each initial call, then keep the exact bytes with the run.
            from verify import samples
            names={'EIS':'DEMO-01_PEIS.mpr','GITT':'DEMO-02_GITT.mpt','PITT':'DEMO-03_PITT.mpt','CV':'DEMO-04_CV.mpt','CA':'DEMO-05_CA.mpt'}
            if s.get('sample') not in names:raise ValueError('请选择 EIS、GITT、PITT、CV 或 CA 合成样本')
            name=names[s['sample']];p=folder/name
            samples(folder)
            if p.suffix=='.mpr':ref=p.with_suffix('.mpt')
            for other in folder.glob('DEMO-*'):
                if other not in (p,ref):other.unlink()
        elif kind=='local':
            roots=[self.home/'inbox']+self.db.cfg.get('local_roots',[])
            def resolve(p):
                path=Path(p)
                if cli:return path.resolve(strict=True)
                if not path.is_absolute():path=self.home/'inbox'/path
                return inside(path,roots)
            p=resolve(s['path']);name=p.name
            if s.get('reference'):ref=resolve(s['reference'])
        elif kind=='upload':
            p,name=self.fetch_upload(s['upload_id'])
            if s.get('reference_upload_id'):ref,_=self.fetch_upload(s['reference_upload_id'])
        elif kind=='archive':
            p,name=self.db.fetch(s['cell_id'],s['file_id'],folder)
        else:raise ValueError('来源仅支持 upload / local / archive')
        if any(f and f.stat().st_size>self.db.cfg.get('max_MB',128)*1024**2 for f in (p,ref)):raise ValueError('输入超过单文件大小限制')
        return p,ref,shortname(name)
    def run(self,body,cli=False,parent=None,x=None):
        x=ident(x or uid());tmp=self.home/'temp'/x;tmp.mkdir()
        old=None
        try:
            if parent:
                old=self.result(parent);orig=self.info(parent)
                src,ref=Path(orig['source']),Path(orig['ref']) if orig.get('ref') else None
                if old['source_kind']=='local' and not cli:
                    roots=[self.home/'inbox']+self.db.cfg.get('local_roots',[])
                    src=inside(src,roots)
                    if ref:ref=inside(ref,roots)
                cli=orig.get('cli_only',False) and cli
                if digest(src)!=old['sha256'] or (ref and digest(ref)!=old['comparison']['reference_sha256']):
                    raise ValueError('原始文件已改变，请创建新任务')
                name=old['name'];kind=old['source_kind']
                cell=body.get('cell_id',orig.get('cell_id',''))
                if kind=='archive' and cell!=orig.get('cell_id'):raise ValueError('数据库来源禁止跨电芯换绑')
                patch=body.get('patch',{})
                if not patch and 'cell_id' not in body:raise ValueError('重拟合需要指定新设置或电芯编号')
                config=change(old['settings'],patch)
            else:
                s=body['source'];kind=s['kind'];src,ref,name=self.source(s,tmp,cli)
                cell=s['cell_id'] if kind=='archive' else body.get('cell_id','')
                config=validate(body.get('settings',{}))
            if kind=='synthetic':
                if cell:raise ValueError('合成样本不得绑定电芯')
                link=dict(status='synthetic',can_write=False,fields=[],candidate_ids=[])
            else:link=self.db.lookup(name,cell,kind=='archive')
            r,d=analyze(src,config,ref)
            if kind=='synthetic':r['notes'].insert(0,'合成数据，仅作流程验证，已隔离 Archive。')
            if old and r['sha256']!=old['sha256']:raise ValueError('源文件在读取时发生变化')
            if r.get('comparison'):r['comparison'].update(source=name,reference='paired.mpt' if kind=='upload' else ref.name)
            r.update(run_id=x,created_at=stamp(),parent_id=parent,source_kind=kind,name=name,link=link,
                     note=str(body.get('note',''))[:500])
            if old:
                r['changed_settings']={k:{'before':old['settings'][k],'after':v} for k,v in config.items() if old['settings'].get(k)!=v}
                r['changes']=difference(old,r) if old['settings']['rows']==config['rows'] and old['classification']['method']==r['classification']['method'] else []
            r['artifacts']=[f for f in FILES if f!='plot.png' or r['status']!='blocked']
            save(r,d,tmp)
            saved=self.folder(x)
            origin=saved/src.name if src.parent==tmp else src
            if ref and ref.parent==tmp:ref=saved/ref.name
            dump(tmp/'_private.json',dict(source=origin,ref=ref,cell_id=cell,cli_only=bool(cli and kind=='local'),
                       file_id=(orig.get('file_id') if parent else body['source'].get('file_id'))))
            tmp.rename(saved)
            return r
        except Exception:
            shutil.rmtree(tmp,ignore_errors=True)
            raise
    def draft(self,x,values):
        r=self.result(x);link=r['link'];state=link['status']
        if r['source_kind']=='synthetic':raise ValueError('合成数据不可入库')
        if r['status']=='blocked':raise ValueError('对照异常，禁止生成入库申请')
        if state in ['ambiguous','conflict','unavailable']:raise ValueError('请先解决查询问题或重复匹配')
        if not isinstance(values,dict):raise ValueError('表单格式错误')
        schema=link['fields'];meta={}
        for q in schema:
            key=q['key'];val=values.get(key,'')
            if key=='cell_id' and state=='matched':val=link['cell']['id']
            if val is None:val=''
            if not isinstance(val,(str,int,float)) or len(str(val))>500:raise ValueError('请检查字段 '+key)
            v=str(val).strip()
            if (q.get('required') and state!='matched' or key=='cell_id') and not v:raise ValueError('必填项 '+q.get('label',key))
            if v and q.get('options') and v not in q['options']:raise ValueError('无效选项 '+key)
            if v:meta[key]=v
        meta['cell_id']=normalize(meta['cell_id'])
        if link.get('requested_id')!=meta['cell_id'] and state=='missing':
            raise ValueError('电芯号变更后，请先用新编号重新查询')
        tables={k:v for k,v in r['tables'].items() if k not in ('impedance','fit_points','circuits')}
        data=dict(run_id=x,parent_id=r['parent_id'],source_sha256=r['sha256'],source_file_id=self.info(x).get('file_id'),
             source_name=r['name'],engine_version=r['version'],classification=r['classification'],metadata=meta,
             dictionary_version=link.get('dictionary_version'),action='add_result' if state=='matched' else 'register_and_add_result',
             settings=r['settings'],quality=r['status'],notes=r['notes'],tables=tables)
        key=hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        draft=key[:24];p=self.home/'drafts'/(draft+'.json')
        with self.lock:
            if not p.exists():dump(p,dict(payload=data,created_at=stamp(),idempotency_key=key,status='pending'))
            row=obj(p)
        return {'draft_id':draft,'state':row['status'],'summary':{k:v for k,v in data.items() if k!='tables'},
            'counts':{k:len(v) for k,v in tables.items()},'can_write':bool(link['can_write'] and self.db.writable and row['status']=='pending')}
    def commit(self,draft,confirmation):
        if not self.db.writable:raise IntranetError('尚未启用真实写入。草稿已在本机保存。')
        with self.lock:
            p=self.home/'drafts'/(ident(draft)+'.json');entry=obj(p);data=entry['payload']
            if entry['status']=='committed':return dict(status='committed',receipt=entry['receipt'])
            if entry['status']!='pending':raise ValueError('上次写入回执不确定，请按幂等键在存档系统核实，勿重复提交')
            cell=data['metadata']['cell_id']
            if confirmation!='确认入库 '+cell:raise ValueError('需要人工输入确认词和电芯编号')
            code=hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            if code!=entry['idempotency_key'] or code[:24]!=draft:raise ValueError('草稿内容已改变')
            live=self.db.lookup(data['source_name'],cell)
            expected='matched' if data['action']=='add_result' else 'missing'
            if live['status']!=expected or live.get('dictionary_version')!=data['dictionary_version']:
                raise ValueError('字典或匹配状态变化，需重新查询并创建草稿')
            entry['status']='uncertain';dump(p,entry)
            try:
                reply=self.db.request('commit',body={'record':data},idem=code)
                if not isinstance(reply,dict) or not reply.get('receipt') or reply.get('cell_id')!=cell:raise IntranetError('回执缺失')
            except Exception:
                raise IntranetError('写入状态未明，禁止重复提交。请在内网按幂等键核验 '+code) from None
            entry.update(status='committed',receipt=str(reply['receipt']),committed_at=stamp());dump(p,entry)
            return dict(status='committed',receipt=entry['receipt'])

def suggest(store,x,prompt):
    prompt=prompt.strip()
    if not 1<=len(prompt)<=1000:raise ValueError('请输入 1 至 1000 字的修改要求')
    r=store.result(x);c=r['settings'];m=r['classification']['method']
    if store.db.cfg.get('prompt',{}).get('path'):
        reply=store.db.request('prompt',body={'run_id':x,'prompt':prompt,'settings':c,'method':m,'allowed':ENUM})
        patch=reply.get('patch') if isinstance(reply,dict) else None
        mode='internal_opencode'
    else:
        mode='offline_rules';patch={}
        num=r'(\d+(?:\.\d+)?)'
        text=prompt.replace('–','-').replace('—','-').replace('～','-')
        seg=re.search(r'第\s*(\d+)\s*(?:个|条)?(?:脉冲|步|段|阶|谱|支)',text)
        win=re.search(num+r'\s*(?:到|至|~|-)\s*'+num+r'\s*(秒|s\b|Hz|赫兹|V\b|伏)',text,re.I)
        if win:
            lo,hi=float(win[1]),float(win[2]);unit=win[3].lower()
            if unit in ('hz','赫兹') and m in ('EIS','MIXED'):patch.update(fmin_Hz=lo,fmax_Hz=hi)
            elif unit in ('s','秒') and m in ('GITT','PITT'):patch[m.lower()+'_window_s']=[lo,hi]
            elif unit in ('v','伏') and m=='CV' and ('氧化' in text or '还原' in text):patch['oxidation_V' if '氧化' in text else 'reduction_V']=[lo,hi]
        if m in ('EIS','MIXED'):
            for model in sorted(ENUM['model'],key=len,reverse=True):
                if re.search(r'(?<![A-Z0-9-])'+re.escape(model)+r'(?![A-Z0-9-])',text,re.I):patch['model']=model;break
            if '双弧' in text:patch['model']='R0-RQ-RQ'
            if '模值加权' in text:patch['weight']='modulus'
            if '等权' in text:patch['weight']='uniform'
            if '只看' in text and seg:patch.update(spectra=[int(seg[1])],plot_segment=int(seg[1]));seg=None
        if m=='CV':
            if '线性基线' in text:patch['baseline']='linear'
            if '不扣基线' in text:patch['baseline']='none'
        if seg and patch:patch={'segments':{seg[1]:patch},'plot_segment':int(seg[1])}
    if not isinstance(patch,dict) or not patch or set(patch)&{'planar_confirmed','confirm_titration','length_um','system'}:
        raise ValueError('没有可靠的参数修改建议。请在 OpenCode 中指定目标与区间，并注明单位。')
    change(c,patch)
    return dict(patch=patch,mode=mode,review='请检查单位、段号及是否完整理解，再执行重拟合')
