"""Compare standard EC-Lab header fields, without copying private comments into reports."""
from pathlib import Path
import sys,collections
from datetime import datetime
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'.opencode/skills/analyze-biologic/scripts'))
import main
from eclab_io import read

def validate(path):
    files=collections.Counter();values=collections.Counter();bad=[]
    for p in sorted(path.glob('*.mpr')):
        ref=p.with_suffix('.mpt')
        if not ref.is_file():continue
        files['pairs']+=1
        try:record=read(p).meta['values']
        except (ValueError,KeyError):
            files['skipped_layout']+=1;continue
        with ref.open('rb') as stream:lines=stream.read(16000).decode('latin1').splitlines()[:70]
        fields=dict(x.split(' : ',1) for x in lines if ' : ' in x)
        n=0
        for k,label in [('electrolyte','Electrolyte'),('electrode_material','Electrode material'),('acquisition_local','Acquisition started on')]:
            value=fields.get(label,'').strip()
            if not value or value.lower() in ('(unspecified)','nan','n/a'):continue
            if k=='acquisition_local':
                for fmt in ('%m/%d/%Y %H:%M:%S.%f','%m-%d-%Y %H:%M:%S','%m/%d/%Y %H:%M:%S'):
                    try:value=datetime.strptime(value,fmt).isoformat(timespec='milliseconds');break
                    except ValueError:pass
            n+=1;values[k]+=1
            if value!=record.get(k):bad.append((p.name,k))
        if n:files['comparable']+=1
    print(dict(files),dict(values),'differences',bad)
    return bool(bad or not values)
if __name__=='__main__':raise SystemExit(validate(Path(sys.argv[1])))
