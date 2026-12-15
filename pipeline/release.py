"""Экспорт проверенных результатов для CI и запуска без видеокарты."""
import argparse
import json
from pathlib import Path

from .cli import ORIGINAL, VARIANTS, checked, read, reports_in, sha, write
from .quality import ROOT, cases


def replay_data(report):
    inputs = {c['id']: c['diff'] for c in cases()}
    answers = {
        sha(inputs[r['id']].encode()): dict(type=r['type'], title=r['title'])
        for r in report['rows'] if r['status'] == 200
    }
    return dict(model=report['params']['model'], prompt=report['params']['prompt'], answers=answers)


def verify(reports, release, variants=VARIANTS):
    index = checked(reports, variants)
    decision = release['decision']
    if index is None or index != decision['index']:
        raise ValueError('Выпуск не прошёл проверку')
    selected = reports[index]
    if (decision['fingerprint'] != sha(json.dumps(reports, sort_keys=True).encode())
            or decision['run_ids'] != [r['run_id'] for r in reports]
            or release['params'] != selected['params'] or release['run_id'] != selected['run_id']
            or release['release_id'] != 'cs-' + selected['run_id'][:10]
            or release['params']['requirements'] != sha((ROOT / 'requirements.txt').read_bytes())):
        raise ValueError('Манифест не соответствует измерениям')
    return selected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--export', type=Path)
    parser.add_argument('--select', choices=['selected', 'previous'])
    args = parser.parse_args()
    target = ROOT / 'artifacts'
    previous = args.select == 'previous'
    if previous and args.export:
        parser.error('Cannot export and roll back simultaneously')
    if previous:
        target = target / 'previous'
    folder = args.export or target
    variants = ORIGINAL if previous else VARIANTS
    reports = reports_in(folder, variants)
    release = read(folder / 'release.json')
    chosen = verify(reports, release, variants)
    replay = replay_data(chosen)
    if args.export:
        target.mkdir(exist_ok=True)
        for i, report in enumerate(reports):
            write(target / f'run{i}.json', report)
        write(target / 'release.json', release)
        write(target / 'replay.json', replay)
    if read(target / 'replay.json') != replay:
        raise ValueError('Сохранённые ответы не совпадают')
    if args.select:
        print(reports.index(chosen))
        return
    print('PASS', release['release_id'], chosen['variant'])


if __name__ == '__main__':
    main()
