"""Check an offline copy of the public EC-Lab fixtures against the recorded reader results."""
from pathlib import Path
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / '.opencode/skills/analyze-biologic/scripts'))
import main  # Select the installed offline runtime on Windows.
from analysis_engine import analyze
from eclab_io import digest


def main_check(directory):
    manifest = json.loads((ROOT / 'examples/public-pairs.json').read_text(encoding='utf-8'))
    failed = 0
    for item in manifest:
        path = directory / item['file']
        ref = path.with_suffix('.mpt')
        if (not path.is_file() or not ref.is_file() or digest(path) != item['mpr_sha256']
                or digest(ref) != item['mpt_sha256']):
            print(path.name, 'Missing or different input bytes')
            failed += 1
            continue
        r, _ = analyze(path, reference=ref, inspect=True)
        c = r['comparison']
        observed = dict(status=c['status'], method=r['classification']['detected'], n=r['n'],
                        layout=r['layout'].split(' · ')[0], fields=len(c['fields']),
                        mismatches=sum(x['mismatch'] for x in c['fields']),
                        missing=sum(x['missing'] for x in c['fields']))
        matched = all(item[k] == v for k, v in observed.items())
        print(path.name, c['status'], 'expected' if matched else observed)
        failed += int(not matched or c['status'] == 'FAIL' or observed['mismatches'] > 0)
    print(len(manifest), 'pairs,', failed, 'unexpected results')
    return int(failed > 0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Local yadg tests/test_x_eclab directory')
    sys.exit(main_check(parser.parse_args().directory))
