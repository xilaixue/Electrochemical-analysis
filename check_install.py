"""Check installer preservation and both local project entries, without changing a real profile."""
import sys,json,shutil,tempfile,os,contextlib,io,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import install

def trial(base):
    install.BASE=base/'backup';test=base/'new project'
    test.mkdir()
    conf=test/'opencode.json'
    entry=test/'.agents/skills/electrochemistry/SKILL.md'
    command=test/'.opencode/commands/electrochem.md'
    solver=test/'.opencode/skills/analyze-biologic/scripts/chat.py'
    configure=lambda **kw:install.register(test,1,**kw)
    assert configure(codex_only=True) and solver.is_file() and entry.is_file()
    assert not conf.exists() and not command.exists()
    assert configure(codex_only=True)
    env={**os.environ,'BIOLOGIC_HOME':str(base/'data')}
    def call(**kw):
        value=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(solver),'--once'],check=True,
                    capture_output=True,env=env,input=json.dumps(kw).encode('utf8'),cwd=test)
        return json.loads(value.stdout)
    msg=call(action='demo',sample='GITT_FINITE')
    assert msg['meta']['decisions'][0]['route']=='finite_slab'
    after=call(action='revise',run_id=msg['meta']['run_id'],params={'diffusion_model':'analytic'})
    assert after['meta']['decisions'][0]['verdict']=='withheld'
    assert after['meta']['parent_id']==msg['meta']['run_id']
    assert call(action='demo',sample='CYCLING')['meta']['method']=='GCPL'
    instruments=call(action='demo',sample='INSTRUMENTS')
    assert len(instruments['meta']['items'])==8 and instruments['meta']['pending']==[2]
    conf.write_text('{"mcp":{"other":{"type":"remote","enabled":false}}}',encoding='utf8')
    instructions=test/'AGENTS.md'
    instructions.write_text('Custom instruction',encoding='utf8')
    assert configure() and configure()
    assert json.loads(conf.read_text(encoding='utf8'))['mcp']['other']['enabled'] is False
    assert instructions.read_text(encoding='utf8').count('## 对话中的 BioLogic 拟合')==1
    assert instructions.read_text(encoding='utf8').startswith('Custom instruction')
    assert command.is_file() and '$ARGUMENTS' in command.read_text(encoding='utf8')
    solver.write_text('# local changes',encoding='utf8')
    assert not configure() and solver.read_text(encoding='utf8')=='# local changes'
    assert configure(upgrade=True) and solver.read_bytes()==(install.SRC/'scripts/chat.py').read_bytes()
    assert any(p.read_text(encoding='utf8')=='# local changes' for p in install.BASE.rglob('chat.py'))
    command.write_text('custom command',encoding='utf8')
    assert not configure(upgrade=True) and command.read_text(encoding='utf8')=='custom command'
    protected=base/'protected';protected.mkdir()
    (protected/'opencode.jsonc').write_text('{}',encoding='utf8')
    assert not install.register(protected,1) and not (protected/'.opencode').exists()
    two=base/'second';two.mkdir()
    assert install.register(two,2)
    assert 'biologic' in json.loads((two/'opencode.json').read_text(encoding='utf8'))['mcp']['servers']

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stdout(io.StringIO()):trial(Path(tmp))
    print('Local project registration, conflict handling, backup, GITT refit and cycling passed.')
