"""Выбор прошедшего проверку варианта и контрольный запрос после запуска."""
import hashlib
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def command(*args, env=None):
    return subprocess.check_output(args, cwd=ROOT, env=env, text=True, encoding='utf8').strip()


def activate(config):
    env = {**os.environ, **config}
    image = 'commitsense:' + config['IMAGE_TAG']
    if command('docker', 'image', 'inspect', '-f', '{{.Id}}', image) != config['IMAGE_ID']:
        raise RuntimeError('Идентификатор образа изменился')
    command('docker', 'compose', 'up', '-d', '--no-build', 'api', env=env)
    command('docker', 'compose', 'exec', '-T', 'api', 'python', '-c',
            'from app.model import warmup; warmup()', env=env)
    result = command(sys.executable, 'tests/smoke.py', 'http://127.0.0.1:' + config['API_PORT'])
    data = json.loads(result)
    for key in ('MODEL', 'PROMPT', 'RELEASE_ID', 'MODE'):
        if data[key.lower()] != config[key]:
            raise RuntimeError('Параметры сервиса не совпадают с выпуском')
    print(result)


def main():
    if sys.argv[1:] not in (['selected'], ['previous']):
        sys.exit('Укажите selected или previous')
    # Проверка gate выполняется в том же окружении, что и при оценке.
    command('docker', 'build', '-q', '--target', 'base', '-t', 'commitsense-base', '.')
    index = command('docker', 'run', '--rm', '-v', f'{ROOT}:/project:ro',
                    'commitsense-base', 'python', '-m', 'pipeline.release', '--select', sys.argv[1])
    folder = ROOT / 'artifacts'
    if sys.argv[1] == 'previous':
        folder = folder / 'previous'
    report = json.loads((folder / f'run{int(index)}.json').read_text('utf8'))
    p = report['params']
    manifest = subprocess.check_output(['docker','compose','exec','-T','ollama','cat',
        '/root/.ollama/models/manifests/registry.ollama.ai/library/' + p['model'].replace(':','/')], cwd=ROOT)

    if hashlib.sha256(manifest).hexdigest() != p['digest']:
        raise ValueError('Изменилась модель')
    service = json.loads(command('docker','compose','config','--format','json'))['services']['api']
    config = dict(MODEL=p['model'], PROMPT=p['prompt'], RELEASE_ID='cs-' + report['run_id'][:10],
                  MODE='live', API_PORT=str(service['ports'][0]['published']),
                  OLLAMA_URL=service['environment']['OLLAMA_URL'],
                  TIMEOUT=str(service['environment']['TIMEOUT']),
                  IMAGE_TAG='build-' + command('git','rev-parse','--short','HEAD') + '-' + uuid.uuid4().hex[:8])
    command('docker', 'compose', 'build', 'api', env={**os.environ, **config})
    config['IMAGE_ID'] = command('docker','image','inspect','-f','{{.Id}}','commitsense:' + config['IMAGE_TAG'])
    deploy(config, ROOT / 'work/active.json')


def deploy(config, state):
    state.parent.mkdir(exist_ok=True)
    try:
        activate(config)
    except Exception:
        if state.exists():
            activate(json.loads(state.read_text('utf8')))
        else:
            command('docker', 'compose', 'stop', 'api')
        raise
    tmp = state.with_suffix('.tmp')
    tmp.write_text(json.dumps(config, indent=2), encoding='utf8')
    tmp.replace(state)


if __name__ == '__main__':
    main()
