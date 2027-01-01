"""Backend adapter for an existing chat. The host supplies authenticated IDs and message history."""
import hashlib,json,re,sys,unicodedata
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import main
from chat import call,with_links
from jobs import Store,FILES,ident
from reply import render

def workspace(root,user,project,thread):
    keys=(user,project,thread)
    if not all(type(v)==str and v.strip() for v in keys):raise ValueError('宿主须提供登录用户、授权项目和会话')
    key=hashlib.sha256(json.dumps(keys,ensure_ascii=False).encode()).hexdigest()
    return Path(root).resolve()/'conversations'/key

def demo_request(prompt,previous=None):
    """Optional offline acceptance prompts. An unmatched intent always returns to OpenCode."""
    text=unicodedata.normalize('NFKC',prompt).strip().upper()
    text=re.sub(r'[\s,。.!]+$','',text)
    text=re.sub(r'[\s,]','',text).replace('–','-').replace('—','-')
    if text in ('跑一组合成多仪器识别','测试合成多仪器识别'):return dict(action='demo',sample='INSTRUMENTS')
    if text in ('跑一组合成批量分析','批量分析合成样例'):return dict(action='demo',sample='BATCH')
    if text in ('跑一组合成有限扩散GITT','跑一组合成GITT有限扩散'):return dict(action='demo',sample='GITT_FINITE')
    if text in ('跑一组合成循环','跑一组合成CYCLING'):return dict(action='demo',sample='CYCLING')
    if text in ('跑一组合成多谱EIS联合拟合','跑一组合成EIS多谱联合拟合','合成多谱EIS联合拟合'):
        return dict(action='demo',sample='EIS_MULTI')
    m=re.fullmatch(r'(?:请)?(?:帮我)?(?:跑|做|分析|测试|生成)(?:一组|一次|一个)?合成(?:数据)?(EIS|GITT|PITT|CV|CA)(?:数据)?(?:给我拟合图和参数|给我拟合图和残差|并拟合|测试)?',text)
    if m:return dict(action='demo',sample=m[1])
    if not previous or previous['source_kind']!='synthetic' or previous['classification']['method']!='EIS':return None
    m=re.fullmatch(r'(?:只保留|频段改成|把频段改成|保留)(\d+(?:\.\d+)?)(?:-|到|至)(\d+(?:\.\d+)?)(?:HZ|赫兹)(?:改成|改为|采用)?(等权|模值加权)(?:重算|拟合|重新拟合)?(?:和上次比较|与上次比较)?',text)
    if m:return dict(action='revise',run_id=previous['run_id'],params=dict(fmin_Hz=float(m[1]),fmax_Hz=float(m[2]),weight='uniform' if m[3]=='等权' else 'modulus'))
    return None

class Conversation:
    def __init__(self,home,base=''):
        self.store=Store(home);self.base=base
    @classmethod
    def scoped(cls,root,user,project,thread,base=''):
        return cls(workspace(root,user,project,thread),base)
    def attachment(self,filename,content,reference=None):
        def stage(name,payload):
            if len(payload)>self.store.db.cfg.get('max_MB',128)*1024**2:raise ValueError('附件超过限制')
            return self.store.upload(name,payload)['upload_id']
        if reference and (not filename.lower().endswith('.mpr') or not reference[0].lower().endswith('.mpt')):
            raise ValueError('同次对照应为 MPR 主文件和 MPT 导出文件')
        obj=dict(kind='upload',upload_id=stage(filename,content))
        if reference:obj['reference_upload_id']=stage(*reference)
        return obj
    def analyze_attachments(self,files,params=None):
        # Call only for an explicit analysis request. Stage files in this thread.
        from workflow import match_pairs
        if not 1<=len(files)<=128:raise ValueError('请选择 1 到 128 份文件')
        staged=[]
        for name,content in files:
            try:staged.append(self.attachment(name,content))
            except ValueError as e:
                if len(files)==1:raise
                staged.append(dict(kind='rejected',name=Path(name).name,problem=str(e)))
        items=match_pairs(staged,self.store)
        if any(s['kind']=='rejected' for s in items):
            from workflow import batch,report
            return with_links(report(self.store,batch(self.store,items,params or {})),self.base)
        request=dict(action='analyze',source=items[0],quick=True) if len(items)==1 else dict(action='batch',items=items)
        return self.tool(dict(request,params=params or {}))
    def tool(self,args,*,reply_to=None):
        # reply_to comes from the authenticated backend history, never from untrusted model text.
        if args.get('action') in ('revise','show','draft','queue'):
            if not reply_to or ('run_id' in args and args['run_id']!=reply_to):
                raise ValueError('需要本对话中明确引用的原消息')
            args={**args,'run_id':ident(reply_to)}
        return with_links(call(self.store,args),self.base)
    def demo(self,text,*,reply_to=None,has_files=False):
        if has_files:return None
        r=self.store.result(reply_to) if reply_to else None
        args=demo_request(text,r)
        if args:return self.tool(args,reply_to=reply_to)
        return None
    def completed(self,part):
        """Pass the actual OpenCode completed tool part, never model or user messages."""
        if part.get('type')!='tool' or part.get('tool')!='biologic_analyze':return None
        state=part.get('state',{})
        if state.get('status')!='completed':return None
        output=state.get('output','')
        if not isinstance(output,str) or '\n\n[biologic_context] ' not in output:return None
        meta=json.loads(output.rsplit('\n\n[biologic_context] ',1)[1])
        if meta.get('type') not in ('analysis','batch'):return None
        return self.tool({'action':'show'},reply_to=meta['run_id'])
    def artifact(self,run_id,name):
        if name not in FILES or name not in self.store.result(run_id)['artifacts']:
            raise ValueError('附件不可用')
        folder=self.store.folder(run_id)
        file=folder/name
        if file.is_symlink() or file.resolve(strict=True).parent!=folder.resolve():raise ValueError('无效的文件引用')
        return file
