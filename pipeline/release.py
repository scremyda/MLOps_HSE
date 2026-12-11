"""Экспорт проверенных результатов для CI и запуска без видеокарты."""
import argparse
import json
from pathlib import Path

from .cli import checked, read, reports_in, sha, write
from .quality import ROOT, accept, cases


def replay_data(report):
    inputs = {c['id']: c['diff'] for c in cases()}
    answers = {
        sha(inputs[r['id']].encode()): dict(type=r['type'], title=r['title'])
        for r in report['rows'] if r['status'] == 200
    }
    return dict(model=report['params']['model'], prompt=report['params']['prompt'], answers=answers)


def verify(reports, release):
    index = checked(reports)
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
    folder = args.export or target
    reports = reports_in(folder)
    release = read(folder / 'release.json')
    chosen = verify(reports, release)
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
        index = reports.index(chosen)
        if args.select == 'previous':
            options = [i for i in range(index) if accept(reports[i]['metrics'], reports[0]['metrics'])]
            if not options:
                raise ValueError('Нет предыдущего допустимого варианта')
            index = options[-1]
        print(index)
        return
    print('PASS', release['release_id'], chosen['variant'])


if __name__ == '__main__':
    main()
