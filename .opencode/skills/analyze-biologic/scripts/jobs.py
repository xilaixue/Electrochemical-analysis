"""Private per-user work area, immutable analyses, explicit revision and staging."""
import datetime,hashlib,os,secrets,json,threading,shutil,re
from pathlib import Path
from devices import SUPPORTED
from analysis_engine import analyze,brief,validate,DEFAULT,ENUM,dump,obj,shortname
from gateway import Gateway,inside,normalize,IntranetError,match_name
from export import save
from eclab_io import digest,read
from collection_io import combine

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
    if 'fixed' in patch or not cfg.get('fixed'):cfg['confirm_fixed']=False
    if patch.get('segments'):
        cfg['segments']=dict(base.get('segments',{}))
        for k,v in patch['segments'].items():
            cfg['segments'][k]={**cfg['segments'].get(k,{}),**v}
    return validate(cfg)
def difference(old,new):
    report=[]
    for tab in ('eis','pulses','pitt','cottrell','pairs','peaks','steps','cycles'):
        tag={'eis':'spectrum','pairs':'cycle','peaks':'branch','cycles':'sequence'}.get(tab,'step')
        before=old['tables'].get(tab,[]);after=new['tables'].get(tab,[])
        for r in after:
            g=[v for v in before if v[tag]==r[tag]]
            if len(g)!=1 or sum(x[tag]==r[tag] for x in after)>1:continue
            for key in ('model','n','excluded','R0_ohm','rms_pct','KK_rms_pct','fit_n','r2','slope','slope_mA_sqrt_s','intercept_mA','D_app_cm2_s','E_peak_V','delta_Ep_mV','Q_mAh','CE_pct','retention_pct','route','holdout_rms_pct','review'):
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
        if ext not in SUPPORTED or not data:raise ValueError('文件为空或格式不支持，请导出带单位的 CSV。')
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
            from device_examples import FILES,write
            if s.get('sample') in FILES:
                name=FILES[s['sample']]
                write(folder/name,s['sample'])
                return folder/name,None,name
            from verify import samples
            names={'EIS':'DEMO-01_PEIS.mpr','EIS_MULTI':'DEMO-06_PEIS.mpr','GITT':'DEMO-02_GITT.mpt','PITT':'DEMO-03_PITT.mpt','CV':'DEMO-04_CV.mpt','CA':'DEMO-05_CA.mpt','GITT_FINITE':'DEMO-07_GITT-finite.mpt','CYCLING':'DEMO-08_GCPL.mpt'}
            if s.get('sample') not in names:raise ValueError('请选择 EIS、EIS_MULTI、GITT、GITT_FINITE、PITT、CV、CA 或 CYCLING 合成样本')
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
    def resolve(self,name,cell,kind,d,config,entries):
        if kind=='synthetic':return dict(status='synthetic',can_write=False,fields=[],candidate_ids=[]),{}
        catalogue={}
        if self.db.enabled:
            try:catalogue=self.db.dictionary()
            except (IntranetError,ValueError,TypeError,OSError,KeyError):
                return dict(status='unavailable',candidate_ids=[],fields=[],can_write=False),{'error':True}
        elif (self.home/'dictionary.json').is_file():
            try:
                raw=obj(self.home/'dictionary.json')
                catalogue=raw.get('data',raw)
                if not catalogue.get('version'):raise ValueError('缺版本号')
            except (OSError,ValueError,TypeError,AttributeError):catalogue={'error':True}
        aliases=catalogue.get('aliases',{})
        def canonical(x):
            val=aliases.get(normalize(x),normalize(x))
            if type(val)==list and len(val)==1:val=val[0]
            if type(val)!=str:raise ValueError('电芯别名未唯一匹配，请检查字典')
            return normalize(val)
        ids=set();identified=0
        for item in d.meta.get('files',[{**d.meta,'name':name}]):
            key=item.get('values',{}).get('cell_id')
            if 'cell_id' in item.get('conflicts',[]):raise ValueError('同一文件内电芯编号冲突')
            filename=item['name'];stem=Path(filename).stem
            hints=match_name(filename,catalogue) if catalogue.get('rules') or stem in aliases else []
            explicit=any(re.search(r.get('pattern',''),stem) for r in catalogue.get('rules',[])[:80])
            strong=hints if explicit or stem in aliases else []
            if key:ids.add(canonical(key))
            if len(strong)==1:ids.add(canonical(strong[0]))
            if key or len(strong)==1:identified+=1
        if entries:
            for entry in entries:
                if entry.get('archive_cell'):ids.add(canonical(entry['archive_cell']))
            if all(e.get('archive_cell') for e in entries):identified=len(entries)
        if cell:ids.add(canonical(cell))
        if len(ids)>1:
            return dict(status='conflict',candidate_ids=sorted(ids),can_write=False,fields=[]),catalogue
        cell_id=next(iter(ids),'')
        if entries and identified<len(entries) and not config['same_cell']:
            d.meta['identity_question']='部分文件缺少唯一电芯编号，请确认所有文件来自同一电芯，再继续。'
        if entries and not cell_id:
            return dict(status='unconfigured',candidate_ids=[],fields=[],can_write=False),catalogue
        link=self.db.lookup(name,cell_id,kind=='archive',dictionary=catalogue)
        if cell_id:link['resolved_id']=cell_id
        return link,catalogue

    def collection(self,items,tmp,cli):
        if not isinstance(items,list) or not 2<=len(items)<=32:raise ValueError('请提供 2 到 32 个同一电芯的文件')
        records=[]
        for i,item in enumerate(items):
            if type(item)!=dict or item.get('kind') not in ('local','upload','archive'):raise ValueError('只支持本机、上传或存档来源')
            folder=tmp/('source-'+str(i));folder.mkdir()
            src,ref,name=self.source(item,folder,cli)
            records.append(dict(source=src,ref=ref,name=name,kind=item['kind'],file_id=item.get('file_id'),
                                archive_cell=item.get('cell_id') if item['kind']=='archive' else None))
        return records

    def run(self,body,cli=False,parent=None,x=None):
        x=ident(x or uid());tmp=self.home/'temp'/x;tmp.mkdir()
        old=None;entries=None;paired=None;proof=None
        try:
            if parent:
                old=self.result(parent)
                if old.get('kind')=='batch':raise ValueError('请指定批次内要重算的序号')
                orig=self.info(parent)
                entries=orig.get('entries')
                src,ref=Path(orig['source']),Path(orig['ref']) if orig.get('ref') else None
                if entries:
                    for item in entries:
                        for k in ('source','ref'):
                            if item.get(k):
                                if not cli and item['kind']=='local':
                                    item[k]=inside(item[k],[self.home/'inbox']+self.db.cfg.get('local_roots',[]))
                                else:item[k]=Path(item[k])
                if old['source_kind']=='local' and not cli:
                    roots=[self.home/'inbox']+self.db.cfg.get('local_roots',[])
                    src=inside(src,roots)
                    if ref:ref=inside(ref,roots)
                cli=orig.get('cli_only',False) and cli
                if not entries and (digest(src)!=old['sha256'] or (ref and digest(ref)!=old['comparison']['reference_sha256'])):
                    raise ValueError('原始文件已改变，请创建新任务')
                name=old['name'];kind=old['source_kind']
                cell=body.get('cell_id',orig.get('cell_id',''))
                if kind=='archive' and cell!=orig.get('cell_id'):raise ValueError('数据库来源禁止跨电芯换绑')
                patch=body.get('patch',{})
                if not patch and 'cell_id' not in body:raise ValueError('重拟合需要指定新设置或电芯编号')
                config=change(old['settings'],patch)
                if patch.get('confirm_fixed') and (set(patch)!={'confirm_fixed'} or not old.get('fixed_proposal') or 'cell_id' in body):
                    raise ValueError('请先提交固定值，再单独确认上次的锁定方案。')
                if config['confirm_fixed']:proof=old.get('fixed_proposal')
            else:
                s=body['source'];kind=s['kind']
                if kind=='collection':
                    entries=self.collection(s['items'],tmp,cli)
                    src,ref,name=entries[0]['source'],None,'EIS-series'
                else:src,ref,name=self.source(s,tmp,cli)
                cell=s['cell_id'] if kind=='archive' else body.get('cell_id','')
                config=validate(body.get('settings',{}))
                if config['confirm_fixed']:raise ValueError('首次运行不可代替用户确认固定参数')
            if kind=='synthetic' and cell:raise ValueError('合成样本不得绑定电芯')
            if entries:
                if sum(Path(e['source']).stat().st_size for e in entries)>self.db.cfg.get('max_MB',128)*1024**2:
                    raise ValueError('多文件总量超出限制')
                dataset,paired=combine(entries,config['channel'])
            else:dataset=read(src,config['channel'])
            link,catalogue=self.resolve(name,cell,kind,dataset,config,entries)
            if entries and link['status']=='conflict':raise ValueError('多文件电芯身份冲突，不能联合拟合')
            r,d=analyze(src,config,ref,dataset=dataset,paired=paired,catalogue=catalogue,link=link,proof=proof)
            if kind=='synthetic':r['notes'].insert(0,'合成数据，仅作流程验证，已隔离 Archive。')
            if old and r['sha256']!=old['sha256']:raise ValueError('源文件在读取时发生变化')
            if r.get('comparison') and not entries:r['comparison'].update(source=name,reference='paired.mpt' if kind=='upload' else ref.name)
            r.update(run_id=x,created_at=stamp(),parent_id=parent,source_kind=kind,name=name,link=link,
                     note=str(body.get('note',''))[:500])
            if old:
                r['changed_settings']={k:{'before':old['settings'].get(k),'after':v} for k,v in config.items() if old['settings'].get(k)!=v}
                r['changes']=difference(old,r) if old['settings']['rows']==config['rows'] and old['classification']['method']==r['classification']['method'] else []
            r['artifacts']=[f for f in FILES if f!='plot.png' or r['status'] not in ('blocked','needs_input','inspected')]
            save(r,d,tmp)
            saved=self.folder(x)
            origin=saved/src.name if src.parent==tmp else src
            if ref and ref.parent==tmp:ref=saved/ref.name
            if entries:
                for entry in entries:
                    for k in ('source','ref'):
                        if entry.get(k) and entry[k].is_relative_to(tmp):entry[k]=saved/entry[k].relative_to(tmp)
                origin=entries[0]['source']
            dump(tmp/'_private.json',dict(source=origin,ref=ref,entries=entries,cell_id=cell,cli_only=bool(cli and kind=='local'),
                       file_id=(orig.get('file_id') if parent else body['source'].get('file_id'))))
            tmp.rename(saved)
            return r
        except Exception:
            shutil.rmtree(tmp,ignore_errors=True)
            raise
    def draft(self,x,values):
        from expert import permit_draft
        r=self.result(x)
        if r.get('kind')=='batch':raise ValueError('禁止整批入库')
        permit_draft(self,x)
        link=r['link'];state=link['status']
        if r['source_kind']=='synthetic':raise ValueError('合成数据不可入库')
        if r['status'] in ('blocked','needs_input','inspected'):raise ValueError('对照异常或等待补充，禁止生成入库申请')
        if r['source_kind']=='collection' and not link.get('resolved_id'):raise ValueError('多文件联合结果缺电芯编号，请先核实身份')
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
        tables={k:v for k,v in r['tables'].items() if k not in ('impedance','fit_points','circuits','drt','ica','semi_integral')}
        data=dict(run_id=x,parent_id=r['parent_id'],source_sha256=r['sha256'],source_file_id=self.info(x).get('file_id'),
             source_name=r['name'],engine_version=r['version'],classification=r['classification'],metadata=meta,
             dictionary_version=link.get('dictionary_version'),action='add_result' if state=='matched' else 'register_and_add_result',
             measurement=r.get('measurement'),settings=r['settings'],quality=r['status'],notes=r['notes'],tables=tables)
        if r['source_kind']=='collection' and link.get('resolved_id')!=meta['cell_id']:raise ValueError('多谱结果不能跨电芯提交')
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
            from expert import permit_draft
            permit_draft(self,data['run_id'])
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
    if not isinstance(patch,dict) or not patch or set(patch)&{'confirm_fixed','same_cell','fixed','planar_confirmed','confirm_titration','length_um','system'}:
        raise ValueError('没有可靠的参数修改建议。请在 OpenCode 中指定目标与区间，并注明单位。')
    change(c,patch)
    return dict(patch=patch,mode=mode,review='请检查单位、段号及是否完整理解，再执行重拟合')
