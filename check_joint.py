"""Regression checks for extraction, provenance, dictionary selection and global EIS fits."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,sys,copy
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'.opencode/skills/analyze-biologic/scripts'))
import main
from verify import multi_sample
from analysis_engine import analyze,obj,validate
from agent_bridge import Conversation
from gateway import Gateway
import numpy as np

def check():
    tests=[]
    def ok(name,expr):
        if not expr:raise AssertionError(name)
        tests.append(name)
    def reject(name,fn):
        try:fn()
        except ValueError:tests.append(name)
        else:raise AssertionError(name)
    with TemporaryDirectory() as tmp:
        host=Conversation(tmp);store=host.store;home=Path(tmp);inbox=home/'inbox'
        multi_sample(inbox);p=inbox/'DEMO-06_PEIS.mpr'
        c=dict(model='R0-RQ',joint=True,shared=['n1'])
        r,d=analyze(p,c,p.with_suffix('.mpt'))
        meta=r['measurement'];t=r['tables']
        ok('paired three unequal grids',r['comparison']['status']=='PASS' and meta['spectrum_count']==3)
        ok('binary material and polarity',meta['values']['electrolyte']=='EL-DEMO' and meta['values']['anode']=='NEG-B' and meta['values']['cell_id']=='DEMO-06')
        ok('acquisition local time',meta['values']['acquisition_local'].endswith('12:00:00.000'))
        ok('measured AC and temperature columns',np.isclose(meta['measured']['abs_Ewe_V']['median'],.005) and meta['measured']['temperature_C']['max']==45)
        ok('spectrum conditions',[v['temperature_C'] for v in t['conditions']]==[5,25,45] and [v['cycle'] for v in t['conditions']]==[1,2,3])
        ok('count real and imaginary once',t['global_fit'][0]['observations']==318)
        ok('shared exponent counted once',t['global_fit'][0]['free']==10 and t['global_fit'][0]['rank']==10)
        ps=t['parameters']
        ok('parameter recovery',np.allclose([q['R0_ohm'] for q in t['eis']],[.008,.006,.005],rtol=.002))
        exp=[q for q in ps if q['parameter']=='n1']
        ok('global estimate',len(set(q['value'] for q in exp))==1 and abs(exp[0]['value']-.86)<.0003 and exp[0]['scope']=='shared')
        ok('global standard errors',len(set(q['local_se'] for q in exp))==1 and exp[0]['local_se']>0)
        ok('per-spectrum raw residuals',len(t['impedance'])==159 and all(x['aicc'] is None for x in t['eis']))
        ok('order invariance',np.isclose(analyze(p,dict(**c,spectra=[3,1,2]))[0]['tables']['global_fit'][0]['weighted_rss'],t['global_fit'][0]['weighted_rss']))
        ok('unshared mode has no global summary','global_fit' not in analyze(p,{'model':'R0-RQ'})[0]['tables'])
        ok('joint requires intentional shared keys',analyze(p,{'joint':True,'model':'R0-RQ'})[0]['status']=='needs_input')
        ok('one scan cannot be joint',analyze(p,dict(**c,spectra=[2]))[0]['status']=='needs_input')
        ok('reject wrong element',analyze(p,dict(**c,initial={'R2_ohm':.03}))[0]['status']=='needs_input')
        ok('reject initial outside constraints',analyze(p,dict(**c,initial={'n1':.99},bounds={'n1':[.6,.95]}))[0]['status']=='needs_input')
        reject('reject invalid bounds',lambda:validate({'bounds':{'R0_ohm':[2,1]}}))
        reject('reject nonphysical exponent',lambda:validate({'initial':{'n1':2}}))
        reject('reject NaN',lambda:validate({'fixed':{'R0_ohm':float('nan')}}))
        reject('cannot claim approval in first call',lambda:host.tool(dict(action='demo',sample='EIS',params={'fixed':{'R0_ohm':1},'confirm_fixed':True})))
        ok('no implicit fixed values',analyze(p,dict(**c,fixed={'R0_ohm':None}))[0]['status']=='needs_input')
        ok('shared and fixed overlap held',analyze(p,dict(**c,fixed={'n1':.86}))[0]['status']=='needs_input')
        ok('fixed numeric value alone is not approval',analyze(p,dict(**c,fixed={'Q1_S_s^n':.14},confirm_fixed=True))[0]['status']=='needs_input')
        opts=dict(**c,segments={'1':{'sample_context':{'soc_pct':20},'bounds':{'n1':[.7,.9]}},'2':{'sample_context':{'soc_pct':60},'bounds':{'n1':[.84,.96]}}})
        v=analyze(p,opts)[0]['tables']
        ok('SOC recorded without extrapolation',v['conditions'][1]['soc_pct']==60 and 'soc_pct' not in v['conditions'][2])
        ok('shared bound intersection',all(z['lower']==.84 and z['upper']==.9 for z in v['parameters'] if z['parameter']=='n1'))
        opts['segments']['1']['bounds']['n1']=[.5,.6]
        ok('disjoint shared boundary stops',analyze(p,opts)[0]['status']=='needs_input')
        catalogue=obj(ROOT/'dictionary.example.json')['data']
        priors=catalogue['eis_profiles']
        m=analyze(p,c,catalogue=catalogue)[0]
        ok('temperature selects reviewed profiles',[x['profile_id'] for x in m['tables']['conditions']]==[q['id'] for q in priors])
        ok('dictionary initial used',np.isclose(m['tables']['parameters'][0]['initial'],priors[0]['initial']['R0_ohm']))
        ok('manual precedence',np.isclose(analyze(p,dict(**c,initial={'R0_ohm':.0075}),catalogue=catalogue)[0]['tables']['parameters'][0]['initial'],.0075))
        ok('anode mismatch stops',analyze(p,dict(**c,sample_context={'anode':'other'}),catalogue=catalogue)[0]['status']=='needs_input')
        ok('ambiguous dictionary stops',analyze(p,c,catalogue=dict(eis_profiles=priors*2))[0]['status']=='needs_input')
        ok('unapproved ignored',analyze(p,c,catalogue=dict(eis_profiles=[dict(x,approved=False) for x in priors]))[0]['status']=='needs_input')
        ok('dictionary missing stops required mode',analyze(p,dict(**c,prior_mode='required'))[0]['status']=='needs_input')
        ok('full temperature interval required',analyze(p,c,catalogue=dict(eis_profiles=[dict(q,temperature_C=[6,7]) for q in priors]))[0]['status']=='needs_input')
        reject('no dictionary locks',lambda:analyze(p,c,catalogue=dict(eis_profiles=[dict(q,fixed={'n1':.82}) for q in priors])))
        ok('approved required lock asks person',analyze(p,c,catalogue=dict(eis_profiles=[dict(q,ask_fixed=['Q1_S_s^n']) for q in priors]))[0]['status']=='needs_input')
        conflict=analyze(p,c,catalogue=catalogue,link={'cell':{'anode':'X'}})[0]
        ok('conflicting cell record cannot select range',conflict['status']=='needs_input' and 'issues' in conflict['tables']['conditions'][0])
        inspected=host.tool(dict(action='analyze',source={'kind':'local','path':p.name},params={'inspect_only':True}))
        ok('inspect-only chat',inspected['meta']['status']=='inspected' and inspected['meta']['measurement']['spectrum_count']==3 and not store.result(inspected['meta']['run_id'])['tables'])
        ok('inspect-only no image','plot.png' not in str(inspected['artifacts']))
        mismatch=inbox/'mismatch.mpt'
        mismatch.write_text(p.with_suffix('.mpt').read_text().replace('\t5\t1\t','\t9\t1\t',1))
        ok('temperature mismatch blocks fit',analyze(p,c,mismatch)[0]['status']=='blocked')
        ok('SOC-filtered profile withheld on missing SOC',analyze(p,c,catalogue=dict(eis_profiles=[dict(q,soc_pct=[0,100]) for q in priors]))[0]['status']=='needs_input')
        a=host.demo('跑一组合成多谱 EIS 联合拟合')
        ok('dialog demo without archive',a['meta']['synthetic'] and a['meta']['global_fit']['n_spectra']==3)
        def revise(msg,patch):
            return host.tool(dict(action='revise',params=patch),reply_to=msg['meta']['run_id'])
        def result(msg):return store.result(msg['meta']['run_id'])
        q=revise(a,{'fixed':{'Q1_S_s^n':None}})
        ok('dialog asks for value','给出' in q['markdown'] and not q['meta']['awaiting_fixed'] and 'plot.png' not in str(q['artifacts']))
        u=revise(q,{'fixed':{'Q1_S_s^n':.14}})
        ok('two-turn proposal',u['meta']['awaiting_fixed'] and 'eis' not in result(u)['tables'])
        reject('cannot approve changed lock together',lambda:revise(u,{'confirm_fixed':True,'fixed':{'Q1_S_s^n':.18}}))
        lock=revise(u,{'confirm_fixed':True})
        v=result(lock)
        ok('confirmed fixed leaves seven free',v['fixed_confirmed'] and v['tables']['global_fit'][0]['free']==7)
        ok('lock remains exact',all(z['scope']=='fixed' and z['local_se'] is None and z['value']==.14 for z in v['tables']['parameters'] if z['parameter']=='Q1_S_s^n'))
        ok('scope change triggers fresh confirmation',revise(lock,{'spectra':[1,2]})['meta']['status']=='needs_input')
        ok('unlock returns unrestricted estimate',result(revise(lock,{'fixed':{}}))['tables']['global_fit'][0]['free']==10)
        ok('proposal unmodified',result(u)['status']=='needs_input')
        src=[]
        for i in range(3):
            filename=f'Scan{i}';multi_sample(inbox,scans=(i,),filename=filename)
            x=inbox/(filename+'.mpr')
            src.append(host.attachment(x.name,x.read_bytes(),(x.with_suffix('.mpt').name,x.with_suffix('.mpt').read_bytes())))
        def multi(items,params=c):
            return host.tool(dict(action='analyze',params=params,source=dict(kind='collection',items=items)))
        (home/'dictionary.json').write_text(json.dumps(catalogue))
        response=multi(src);v=result(response)
        ok('collection, per-part pairing',v['comparison']['status']=='PASS' and len(v['comparison']['comparisons'])==3)
        ok('single vs multiple files',np.allclose([x['value'] for x in m['tables']['parameters']],[x['value'] for x in v['tables']['parameters']],rtol=1e-6))
        ok('original row index',v['tables']['eis'][2]['source_row_start']==1 and v['tables']['impedance'][-1]['source_row']==55)
        ok('collection revision',result(revise(response,{'weight':'uniform'}))['settings']['weight']=='uniform')
        reject('duplicate files',lambda:multi([src[0],src[0]]))
        multi_sample(inbox,cell='UNRELATED',scans=(0,),filename='other')
        reject('different cell',lambda:multi([src[0],dict(kind='local',path='other.mpr')]))
        bad=copy.deepcopy(src);bad[0]['reference_upload_id']=src[1]['reference_upload_id']
        ok('one bad pair blocks all',multi(bad)['meta']['status']=='blocked')
        (home/'dictionary.json').unlink()
        text=[dict(kind='local',path=f'Scan{i}.mpt') for i in range(2)]
        ask=multi(text)
        ok('anonymous files need human grouping',ask['meta']['status']=='needs_input')
        reject('pending cannot be staged',lambda:store.draft(ask['meta']['run_id'],{}))
        ok('same-cell user reply continues',result(revise(ask,{'same_cell':True}))['tables']['global_fit'][0]['n_spectra']==2)
        class Archive(Gateway):
            def __init__(self):
                super().__init__(home);self.cfg={'mapping_confirmed':True}
            def request(self,name,params=None,**kw):
                if name=='dictionary':return copy.deepcopy(catalogue)
                if name=='cells':return [dict(id='DEMO-06',electrolyte='EL-DEMO',cathode='POS-A',anode='NEG-B',temperature_C=25)]
                raise AssertionError(name)
        store.db=Archive()
        remote=result(host.tool(dict(action='analyze',source={'kind':'local','path':p.name},params=c)))
        ok('online dictionary lookup from embedded cell ID',remote['link']['status']=='matched' and remote['tables']['conditions'][0]['profile_id']==priors[0]['id'])
        ok('measured T precedes cell default',remote['tables']['conditions'][2]['temperature_C']==45)
        ok('synthetic isolation with configured archive',host.demo('跑一组合成多谱 EIS 联合拟合')['meta']['status']=='ready')
    print(len(tests),'passed',tests)
if __name__=='__main__':check()
