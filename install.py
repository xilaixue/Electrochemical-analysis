"""Offline Windows CPython 3.11 x64 bootstrap. No network, shell evaluation or pip."""
import sys,os,struct,hashlib,zipfile,shutil,tempfile,subprocess,json
from pathlib import Path,PurePosixPath
ROOT=Path(__file__).resolve().parent
SRC=ROOT/'.opencode/skills/analyze-biologic'
BASE=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'BioLogicLab'
ENV=BASE/'runtime-1.0-cp311'
def digest(path):
    with open(path,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def extract(folder):
    manifest=json.loads((ROOT/'wheels.json').read_text(encoding='utf-8'))
    if len(manifest)!=14:raise RuntimeError('依赖清单不完整，请检查压缩包')
    for name,value in manifest.items():
        path=ROOT/'wheels'/name
        if path.name!=name or path.suffix!='.whl' or digest(path)!=value:raise RuntimeError('依赖包未通过校验 '+name)
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                parts=PurePosixPath(info.filename).parts
                if not parts or PurePosixPath(info.filename).is_absolute() or any(':' in i or '\\' in i or i in ['.','..'] for i in parts):raise RuntimeError('无效的 wheel 路径')
                if info.is_dir():continue
                if parts[0].endswith('.data'):
                    if parts[1] in ('purelib','platlib'):parts=parts[2:]
                    elif parts[1]=='data':parts=('_assets',)+parts[2:]
                    else:raise RuntimeError('不支持的 wheel 数据目录')
                dest=folder.joinpath(*parts);dest.parent.mkdir(exist_ok=True,parents=True)
                with z.open(info) as inp,dest.open('xb') as out:shutil.copyfileobj(inp,out)
    (folder/'READY').write_text(digest(ROOT/'wheels.json'),encoding='ascii')
def install():
    if os.name!='nt' or sys.version_info[:2]!=(3,11) or struct.calcsize('P')!=8 or sys.implementation.name!='cpython':
        raise RuntimeError('需要 Windows x64 的 CPython 3.11。请用 py -3.11 启动。')
    BASE.mkdir(parents=True,exist_ok=True)
    if not ENV.exists():
        temp=Path(tempfile.mkdtemp(dir=BASE,prefix='runtime-'))
        try:
            print('正在校验并解包离线依赖…',flush=True)
            extract(temp);temp.rename(ENV)
        finally:
            if temp.exists():shutil.rmtree(temp)
    elif not (ENV/'READY').exists() or (ENV/'READY').read_text()!=digest(ROOT/'wheels.json'):
        raise RuntimeError('发现同名但内容不同的依赖目录。为保护已有环境，请让本机维护人员先核对 '+str(ENV))
    work=Path(os.environ.get('BIOLOGIC_HOME') or BASE);work.mkdir(exist_ok=True,parents=True)
    cfg=work/'settings.json'
    if not cfg.exists():shutil.copyfile(ROOT/'settings.example.json',cfg)
    for cmd in ['doctor','selftest']:
        subprocess.run([sys.executable,'-I','-X','utf8','-B',str(SRC/'scripts/main.py'),cmd],check=True)
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--project',type=Path,default=ROOT)
    parser.add_argument('--codex-only',action='store_true',help='仅安装 Codex 项目入口和共享求解器')
    parser.add_argument('--major',type=int,choices=[1,2])
    parser.add_argument('--upgrade',action='store_true',help='备份后升级指定项目的旧版 analyze-biologic')
    parser.add_argument('--choose-project',action='store_true')
    parser.add_argument('--runtime-only',action='store_true')
    args=parser.parse_args()
    subprocess.run([sys.executable,'-I','-X','utf8','-B',str(ROOT/'check_chat.py'),'--quick'],check=True)
    print('离线自检完成。服务端配置位于',cfg)
    if args.runtime_only:
        print('已按要求仅安装计算依赖，保留原项目配置。');return
    if args.choose_project:
        folder=input('请输入现有 Agent 使用的 OpenCode 项目目录。直接回车仅配置解压目录。\n> ').strip().strip('"')
        if folder:args.project=Path(folder)
    project=args.project.resolve(strict=True)
    if not project.is_dir():raise ValueError('请选择现有 OpenCode 项目目录')
    if args.codex_only:
        if not register(project,None,args.upgrade,codex_only=True):raise RuntimeError('项目入口存在冲突')
        return
    major=args.major or detect_major()
    for v in (1,2):
        save_json(ROOT/f'merge-v{v}.json',fragment(project,v))
    if major not in (1,2) and args.choose_project:
        choice=input('请按部署版本输入 OpenCode 主版本号 1 或 2。留空仅生成配置片段。\n> ').strip()
        if choice in ('1','2'):major=int(choice)
    if major not in (1,2):
        print('没有识别到 OpenCode 版本。请在运行 OpenCode 的账户下加 --major 1 或 --major 2 重新执行。')
        raise RuntimeError('请为 OpenCode 指定版本。')
    if not register(project,major,args.upgrade):raise RuntimeError('已有项目保持原样，尚未完成注册。')

def save_json(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def detect_major():
    try:
        exe=shutil.which('opencode')
        if not exe:return None
        env={**os.environ,'OPENCODE_DISABLE_AUTOUPDATE':'true','OPENCODE_DISABLE_MODELS_FETCH':'true'}
        line=subprocess.run([exe,'--version'],timeout=12,env=env,capture_output=True,check=True,text=True).stdout.strip().splitlines()[-1]
        return int(line.lstrip('v').split('.')[0])
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):return None
def fragment(project,major):
    script=project/'.opencode/skills/analyze-biologic/scripts/chat.py'
    command=[sys.executable,'-I','-B','-X','utf8',str(script)]
    server=dict(type='local',command=command)
    if major==1:server.update(enabled=True,timeout=300000)
    else:server.update(protocol='legacy',codemode=False,timeout={'execution':300000})
    mcp={'biologic':server}
    return {'mcp':mcp if major==1 else {'servers':mcp}}
def matching(a,b):
    def manifest(folder):
        return {p.relative_to(folder):digest(p) for p in folder.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
    return manifest(a)==manifest(b)
def register(project,major,upgrade=False,codex_only=False):
    # Only add a new server. Preserve existing config and back up touched user files.
    import datetime
    config=project/'opencode.json';instructions=project/'AGENTS.md'
    dest=project/'.opencode/skills/analyze-biologic'
    backup=BASE/'project-backups'/datetime.datetime.now().strftime('%Y%m%d%H%M%S%f')
    changed=[]
    def amend(path,write):
        if path.is_symlink():raise RuntimeError('拒绝编辑链接，请检查 '+str(path))
        prior=None
        if path.exists():
            prior=backup/path.relative_to(project)
            prior.parent.mkdir(parents=True,exist_ok=True)
            if path.is_dir():shutil.copytree(path,prior)
            else:shutil.copy2(path,prior)
        changed.append((path,prior))
        if path.is_dir():shutil.rmtree(path)
        path.parent.mkdir(parents=True,exist_ok=True)
        write(path)
    if not dest.resolve().is_relative_to(project) or dest.is_symlink():raise RuntimeError('技能路径超出项目或为链接')
    copy=dest!=SRC
    if copy and dest.is_dir():
        if any(f.is_symlink() for f in dest.rglob('*')):raise RuntimeError('技能目录下含链接，请手动核对')
        copy=not matching(SRC,dest)
        if copy and (not upgrade or not (dest/'SKILL.md').is_file() or 'name: analyze-biologic' not in (dest/'SKILL.md').read_text(encoding='utf-8-sig')):
            print('目标已有同名技能，已保留。确定升级旧版可加 --upgrade。',dest)
            return False
    elif copy and dest.exists():raise ValueError('同名目标不是目录')
    entry_path=Path('.agents/skills/electrochemistry/SKILL.md' if codex_only else '.opencode/commands/electrochem.md')
    target=project/entry_path
    if not target.resolve().is_relative_to(project) or target.is_symlink():raise RuntimeError('入口路径超出项目或为链接')
    # Upgrade only unmodified entries from the 1.4 release. Read text to normalize Windows newlines.
    replace_entry=False
    if target.exists():
        old_text=target.read_text(encoding='utf-8-sig') if target.is_file() else ''
        if old_text!=(ROOT/entry_path).read_text(encoding='utf-8'):
            previous_hash='07273cfea113e1850739c0769306e6c3c68d631f98697b8de65724a5c1722029' if codex_only else 'dcbb8731890574f50172de162ddcdccbe62ee01a66149ec91041ad538f289cef'
            if not upgrade or hashlib.sha256(old_text.encode()).hexdigest()!=previous_hash:
                print('保留已有同名入口，请核对后手动合并。',target)
                return False
            replace_entry=True
    if not codex_only:
        old={}
        if (project/'opencode.jsonc').exists() or any((project/'.opencode'/f).exists() for f in ('opencode.json','opencode.jsonc')):
            print('保留已有分层配置。按 START.txt 合并对应 merge-v 文件及技能。');return False
        if config.exists():
            try:old=json.loads(config.read_text(encoding='utf-8-sig'))
            except ValueError:
                print('现有配置包含注释或非标准 JSON，已保留。按 START.txt 手动合并。');return False
        branch=old.setdefault('mcp',{})
        if not isinstance(branch,dict):raise ValueError('无法合并现有 mcp 配置')
        if major==2:
            if any(isinstance(v,dict) and 'type' in v for v in branch.values()):
                print('现有配置似乎为 OpenCode 1.x，请核对主版本。');return False
            branch=branch.setdefault('servers',{})
        elif 'servers' in branch:
            print('现有配置似乎为 OpenCode 2.x，请核对主版本。');return False
        if not isinstance(branch,dict):raise ValueError('无法合并现有 mcp.servers 配置')
        entry=fragment(project,major)['mcp']
        new=(entry if major==1 else entry['servers'])['biologic']
        if 'biologic' in branch and branch['biologic']!=new:
            print('已存在其他 biologic 配置，原样保留。按 START.txt 核对后合并。');return False
        branch['biologic']=new
        rule=(ROOT/'AGENTS.md').read_text(encoding='utf-8').strip()
        if not instructions.exists() and (project/'CLAUDE.md').is_file():instructions=project/'CLAUDE.md'
        body=instructions.read_text(encoding='utf-8-sig') if instructions.exists() else ''
    try:
        if copy:amend(dest,lambda p:shutil.copytree(SRC,p,ignore=shutil.ignore_patterns('__pycache__','*.pyc')))
        if replace_entry or not target.exists():amend(target,lambda p:shutil.copy2(ROOT/entry_path,p))
        if codex_only:
            if backup.exists():print('已备份旧版技能。',backup)
            print('请在此目录重新打开 Codex 并选择 /skills。',project)
            return True
        if not config.exists() or json.loads(config.read_text(encoding='utf-8-sig'))!=old:
            amend(config,lambda p:save_json(p,old))
        # Upgrade the exact bundled guidance in place without removing custom instructions.
        previous=rule.split('### 科学判断')[0].strip().replace('在 OpenCode 加载 analyze-biologic，在 Codex 加载 electrochemistry，按相应入口调用本地分析。','主动加载 analyze-biologic，再使用 biologic 下的 analyze 工具。')
        if rule not in body:
            v14=rule.split('### 仪器识别和复核')[0].strip()
            if v14 in body:updated=body.replace(v14,rule,1)
            elif previous in body:updated=body.replace(previous,rule,1)
            else:updated=body.rstrip()+'\n\n'+rule+'\n'
            amend(instructions,lambda p:p.write_text(updated,encoding='utf-8'))
    except Exception:
        for path,prior in reversed(changed):
            if path.is_dir():shutil.rmtree(path)
            else:path.unlink(missing_ok=True)
            if prior:
                if prior.is_dir():shutil.copytree(prior,path)
                else:shutil.copy2(prior,path)
        raise
    if backup.exists():print('已备份本次改动前的项目文件，请保存在受控位置，不要提交版本库。',backup)
    print('项目对话工具已配置。请重载原 OpenCode 项目，然后输入“跑一组合成 EIS，给我拟合图和参数”。',project)
    return True
if __name__=='__main__':
    try:install()
    except Exception as exc:
        print('安装未完成。',str(exc),file=sys.stderr);sys.exit(1)
