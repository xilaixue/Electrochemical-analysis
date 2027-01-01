"""Regenerate the public worked examples in a new folder, using only synthetic inputs."""
from pathlib import Path
import argparse
import base64
import json
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / '.opencode/skills/analyze-biologic/scripts'))
from agent_bridge import Conversation
from verify import samples
from eclab_io import digest


def generate(out):
    out.mkdir(parents=True, exist_ok=False)
    samples(out / 'demo')
    with tempfile.TemporaryDirectory() as directory:
        thread = Conversation(directory, '/agent/results')

        def record(folder, message, parent=None):
            meta = message['meta']
            if not meta['synthetic'] or meta['parent_id'] != parent:
                raise ValueError('Only synthetic results with a verified parent are allowed')
            run = meta['run_id']
            result = thread.store.result(run)
            source = out / 'demo' / result['name']
            if source.parent != out / 'demo' or result['sha256'] != digest(source):
                raise ValueError('Generated input differs from demo')
            if result.get('comparison'):
                check = result['comparison']
                if check['status'] != 'PASS' or check['reference_sha256'] != digest(source.with_suffix('.mpt')):
                    raise ValueError('Synthetic pair validation failed')
            target = out / 'examples' / folder
            target.mkdir(parents=True)
            (target / 'message.json').write_text(json.dumps(message, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
            for name in ('result.json', 'plot.png', 'series.csv', 'analysis.xlsx', 'report.html'):
                shutil.copyfile(thread.artifact(run, name), target / name)
            # One copy of each image in the public tree. Runtime HTML exports remain self-contained.
            report = target / 'report.html'
            uri = 'data:image/png;base64,' + base64.b64encode((target / 'plot.png').read_bytes()).decode()
            html = report.read_text(encoding='utf-8')
            if html.count(uri) != 1:
                raise ValueError('Report and plot differ')
            report.write_text(html.replace(uri, 'plot.png'), encoding='utf-8')
            print(folder, meta['method'], result['n'], meta['status'], flush=True)
            return run

        for folder,prompt,size in [('instruments','跑一组合成多仪器识别',8),('batch','跑一组合成批量分析',4)]:
            msg=thread.demo(prompt)
            run=msg['meta']['run_id']
            parent=thread.store.result(run)
            rows=parent['tables']['batch']
            if len(rows)!=size or any('run_id' not in row or thread.store.result(row['run_id'])['source_kind']!='synthetic' for row in rows):
                raise ValueError('Invalid synthetic batch')
            target=out/'examples'/folder
            target.mkdir(parents=True)
            (target/'message.json').write_text(json.dumps(msg,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
            for name in ('result.json','analysis.xlsx'):
                shutil.copyfile(thread.artifact(run,name),target/name)
            print(folder,parent['counts'],flush=True)
        record('gitt-finite', thread.demo('跑一组合成有限扩散 GITT'))
        record('cycling', thread.demo('跑一组合成循环'))
        record('joint', thread.demo('跑一组合成多谱 EIS 联合拟合'))
        first = record('turn1', thread.demo('跑一组合成 EIS，给我拟合图和参数。'))
        record('turn2', thread.demo('只保留 1–10000 Hz，改成等权，和上次比较。', reply_to=first), first)
        record('ca', thread.tool(dict(action='demo', sample='CA', params={'cottrell_window_s':[1.,10.]})))
        for method in ('GITT', 'PITT', 'CV'):
            name = method.lower()
            parent = record(name, thread.demo('跑一组合成 '+method))
            if method == 'CV':
                continue
            # These hypothetical assumptions apply ONLY to the specified generated signals.
            params = dict(system='insertion_half', length_um=10, planar_confirmed=True, confirm_titration=True)
            if method == 'PITT':
                params['initial_V'] = 3.0
            revised = thread.tool(dict(action='revise', params=params), reply_to=parent)
            record(name+'-slab', revised, parent)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='New destination directory')
    generate(parser.parse_args().output)
