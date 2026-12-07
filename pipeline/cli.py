"""Команды подготовки, измерения, проверки и регистрации выпуска."""
import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import time
from pathlib import Path

import httpx

from app import model
from app.main import invalid
from . import tracking
from .quality import DATA, ROOT, accept, cases, score

VARIANTS = [('qwen2.5-coder:7b', 'v1'), ('qwen2.5-coder:14b', 'v1'),
            ('qwen2.5-coder:14b', 'v2')]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    tmp.replace(path)


def read(path):
    return json.loads(path.read_text('utf8'))


def prepare(folder):
    cases()
    commit = os.environ['GIT_SHA']
    if not re.fullmatch('[0-9a-f]{40}', commit):
        raise ValueError('Set GIT_SHA from git rev-parse HEAD')
    inputs = dict(commit=commit, eval_sha256=sha(DATA.read_bytes()),
                  requirements=sha((ROOT / 'requirements.txt').read_bytes()),
                  python=platform.python_version(), **model.OPTIONS)
    for package in ['httpx', 'fastapi', 'pydantic']:
        inputs[package] = importlib.metadata.version(package)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'inputs.json'
    if path.exists() and read(path) != inputs:
        raise ValueError('Use a new run ID')
    write(path, inputs)


def measure(case, name, version):
    start = time.perf_counter()
    row = {'id': case['id']}
    status = invalid(case['diff'])
    if not status:
        try:
            label, desc, tin, tout = model.generate(case['diff'], name, version)
            row.update(type=label, title=f'{label}: {desc}', input_tokens=tin, output_tokens=tout)
            status = 200
        except httpx.TimeoutException:
            status = 504
        except httpx.HTTPError:
            status = 503
        except ValueError:
            status = 502
    row.update(status=status, seconds=round(time.perf_counter() - start, 5))
    return row


def evaluate(folder):
    inputs = read(folder / 'inputs.json')
    if inputs['eval_sha256'] != sha(DATA.read_bytes()):
        raise ValueError('Dataset changed')
    for i, (name, version) in enumerate(VARIANTS):
        path = folder / f'run{i}.json'
        digest = model.digest(name)
        if not digest:
            raise ValueError(f'Missing {name}')
        params = dict(inputs, model=name, digest=digest, prompt=version, mode='live',
                      prompt_sha256=sha(model.prompt(version).encode()),
                      command=f'python -m pipeline.cli evaluate --run {folder.name}')
        if path.exists():
            report = read(path)
            if report['params'] != params:
                raise ValueError('Incompatible retry')
        else:
            warm = httpx.post(model.URL + '/api/generate', json={
                'model': name, 'options': model.OPTIONS, 'stream': False,
                'prompt': 'Reply OK', 'keep_alive': '10m'}, timeout=240)
            warm.raise_for_status()
            rows = [measure(c, name, version) for c in cases()]
            loaded = httpx.get(model.URL + '/api/ps').json()['models']
            gpu = next((m['size_vram'] for m in loaded if m['name'] == name), 0)
            report = dict(variant=f'{name}-{version}', params=params, rows=rows,
                          metrics=dict(score(rows), vram_bytes=gpu,
                                       total_seconds=sum(r['seconds'] for r in rows)))
            write(path, report)
        if 'run_id' not in report:
            tracking.record(report, model.prompt(version))
            write(path, report)
        print(report['variant'], report['metrics'], flush=True)


def choose(metrics):
    eligible = [i for i, m in enumerate(metrics) if accept(m, metrics[0])]
    return max(eligible, key=lambda i: (metrics[i]['macro_f1'], -metrics[i]['p95']), default=None)


def checked(reports):
    if len(reports) != len(VARIANTS):
        raise ValueError('Incomplete comparison')
    for report, (name, version) in zip(reports, VARIANTS):
        p = report['params']
        if (p['mode'] != 'live' or p['eval_sha256'] != sha(DATA.read_bytes())
                or p['prompt_sha256'] != sha(model.prompt(version).encode())
                or (p['model'], p['prompt']) != (name, version) or not report.get('run_id')):
            raise ValueError('Incompatible report')
        if any(report['metrics'][k] != v for k, v in score(report['rows']).items()):
            raise ValueError('Metrics mismatch')
    return choose([r['metrics'] for r in reports])


def reports_in(folder):
    return [read(folder / f'run{i}.json') for i in range(len(VARIANTS))]


def validate(folder, blocked=False):
    if blocked:
        # Отдельный учебный сбой. Сохранённые ответы модели остаются неизменными.
        if not (folder / 'inputs.json').exists():
            raise ValueError('No inputs')
        rows = [dict(id=c['id'], status=503, seconds=0) for c in cases()]
        metrics = score(rows)
        write(folder / 'blocked.json', dict(simulation=True, metrics=metrics))
        if not accept(metrics):
            raise ValueError('Simulated outage: quality gate blocked')
    reports = reports_in(folder)
    index = checked(reports)
    decision = dict(index=index, run_ids=[r['run_id'] for r in reports],
                    fingerprint=sha(json.dumps(reports, sort_keys=True).encode()))
    write(folder / 'decision.json', decision)
    if index is None:
        raise ValueError('No eligible release')
    return decision


def publish(folder):
    decision = read(folder / 'decision.json')
    reports = reports_in(folder)
    index = checked(reports)
    if (index is None or index != decision['index']
            or decision['fingerprint'] != sha(json.dumps(reports, sort_keys=True).encode())):
        raise ValueError('Missing or stale gate')
    path = folder / 'release.json'
    if path.exists():
        if read(path)['decision'] != decision:
            raise ValueError('Release already exists')
        return
    report = reports[index]
    registry = tracking.register(report)
    release = dict(decision=decision, registry=registry, params=report['params'],
                   run_id=report['run_id'], release_id='cs-' + report['run_id'][:10])
    write(path, release)
    print(release)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('step', choices=['prepare', 'evaluate', 'validate', 'publish', 'check'])
    parser.add_argument('--run', default='local')
    parser.add_argument('--blocked', action='store_true')
    args = parser.parse_args()
    if not re.fullmatch(r'[\w-]+', args.run):
        parser.error('Invalid run ID')
    folder = ROOT / 'work' / args.run
    if args.step == 'check':
        folder = ROOT / 'artifacts'
        reports = reports_in(folder)
        index = checked(reports)
        release = read(folder / 'release.json')
        if index is None or reports[index]['run_id'] != release['run_id']:
            raise ValueError('Gate failed')
        print('PASS', release['release_id'])
    elif args.step == 'validate':
        validate(folder, args.blocked)
    elif args.step == 'evaluate' and args.blocked:
        write(folder / 'scenario.json', {'simulation': 'model unavailable'})
    else:
        {'prepare': prepare, 'evaluate': evaluate, 'publish': publish}[args.step](folder)


if __name__ == '__main__':
    main()
