"""Optional pyimpspec reference run, isolated from the application and its wheelhouse."""
from importlib.metadata import version
from pathlib import Path
import sys
import numpy as np
import pyimpspec as pi

sys.path.insert(0,str(Path(__file__).resolve().parent/'.opencode/skills/analyze-biologic/scripts'))
from eis import one,predict

def run():
    print('pyimpspec',version('pyimpspec'))
    f=np.geomspace(1e5,1e-2,61)
    rng=np.random.default_rng(1429)
    for model,cdc,initial in [
        ('R0-RC','R(RC)',[dict(R=5),dict(R=20),dict(C=.0002)]),
        ('R0-RQ','R(RQ)',[dict(R=5),dict(R=20),dict(Y=.0002,n=.85)]),
        ('R0-RQ-RQ','R(RQ)(RQ)',[dict(R=5),dict(R=20),dict(Y=.0002,n=.85),dict(R=40),dict(Y=.03,n=.8)])]:
        n=1 if model=='R0-RC' else .89
        z=4+1/(1/22+.00017*(2j*np.pi*f)**n)
        if cdc.count('Q')==2:z+=1/(1/36+.027*(2j*np.pi*f)**.82)
        z+=.002*(rng.normal(size=len(z))+1j*rng.normal(size=len(z)))
        c=pi.parse_cdc(cdc)
        for e,params in zip(c.get_elements(),initial):e.set_values(**params)
        r=pi.fit_circuit(c,pi.DataSet(f,z),method='least_squares',weight='unity',num_procs=1)
        values=r.get_parameters()
        ref={f'R{j}_ohm':values[f'R_{j+1}']['R'].value for j in range(cdc.count('R'))}
        if 'C' in cdc:ref['C1_F']=values['C_1']['C'].value
        for j in range(1,cdc.count('Q')+1):
            ref[f'Q{j}_S_s^n']=values[f'Q_{j}']['Y'].value
            ref[f'n{j}']=values[f'Q_{j}']['n'].value
        ours=one(f,z,model,'uniform')['params']
        delta=max(abs(ours[k]/v-1) for k,v in ref.items())
        rms=np.sqrt(np.mean(abs((predict(f,model,ours)-r.get_impedances())/z)**2))
        print(model,'max_relative_param_difference=%.6g relative_spectrum_rms=%.6g'%(delta,rms))
        # Signed versus squared point errors change noisy optima. Test forward equivalence separately.
        assert np.allclose(predict(f,model,ref),r.get_impedances(),rtol=1e-10,atol=1e-11)
        assert delta<.001 and rms<1e-4

if __name__=='__main__':run()
