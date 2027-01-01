"""Small generated test records for exercising readers. No lab data or vendor libraries."""
import numpy as np

FILES={'PRINCETON':'DEMO-VersaStudio.par','GAMRY':'DEMO-Gamry.DTA','AUTOLAB':'DEMO-NOVA.csv',
       'CHI':'DEMO-CHI.txt','ZAHNER':'DEMO-impedance.ism','NEWARE':'DEMO-BTS.csv','LAND':'DEMO-cycler.tsv'}

def write(path,sample):
    f=np.logspace(5,-2,57)
    z=2+15/(1+2j*np.pi*f*.01)
    if sample=='ZAHNER':
        n=len(f)
        data=np.array([f,abs(z),np.angle(z),np.arange(n)],dtype='>f8')
        path.write_bytes(bytes.fromhex('0000fffffffe')+(n-1).to_bytes(6,'big')+
                         data.tobytes()+np.full(n,1000,dtype='>i2').tobytes())
        return
    if sample=='PRINCETON':
        rows=['<Application>','Name=VersaStudio','</Application>','<Instrument>','Type=VersaSTAT4','</Instrument>',
              '<Segment1>','Definition=Segment #, Point #, E(V), I(A), Elapsed Time(s), Frequency(Hz), Z Real, Z Imag']
        rows.extend(f'1,{j},3.5,0,{j},{x},{y.real},{y.imag}' for j,(x,y) in enumerate(zip(f,z)))
        rows.append('</Segment1>')
    elif sample=='GAMRY':
        rows=['EXPLAIN','TAG\tEISPOT','PSTAT\tPSTAT\tREF3000\tPotentiostat','ZCURVE\tTABLE',
              '\tPt\tTime\tFreq\tZreal\tZimag','\t#\ts\tHz\tohm\tohm']
        rows.extend(f'\t{j}\t{j}\t{x}\t{y.real}\t{y.imag}' for j,(x,y) in enumerate(zip(f,z)))
    elif sample=='AUTOLAB':
        rows=['Instrument: Metrohm Autolab PGSTAT302N',"Frequency (Hz);Z' (Ω);-Z'' (Ω)"]
        rows.extend(f'{x};{y.real};{-y.imag}' for x,y in zip(f,z))
    elif sample=='CHI':
        rows=['Instrument Model: CHI660E','Cyclic Voltammetry','Time/s,Potential/V,Current/A']
        E=np.linspace(.1,.9,201)
        for j,v in enumerate(np.r_[E,E[-2::-1]]):
            i=.0004*np.exp(-((v-.61)/.06)**2) if j<=200 else -.0003*np.exp(-((v-.48)/.06)**2)
            rows.append(f'{j*.1},{v},{i}')
    elif sample in ('NEWARE','LAND'):
        new=sample=='NEWARE'
        rows=(['Instrument: Neware CT-4008T','Cycle Index,Step Index,Total Time,Current(A),Voltage(V)']
              if new else ['设备型号: 蓝电 CT2001A','循环序号\t工步序号\t总时间(s)\t电流(mA)\t电压(mV)'])
        for j in range(240):
            sec=j*30
            charge=j%120<60
            current=1 if charge else -.98
            mv=3200+14*(j%60 if charge else 59-j%60)
            cycle,step=1+j//120,1+j//60
            rows.append(f'{cycle},{step},{sec//3600:02d}:{sec//60%60:02d}:{sec%60:02d},{current/1000},{mv/1000}'
                        if new else f'{cycle}\t{step}\t{sec}\t{current}\t{mv}')
    else:raise ValueError('未知演示文件')
    path.write_bytes(('\n'.join(rows)+'\n').encode('utf-8'))
