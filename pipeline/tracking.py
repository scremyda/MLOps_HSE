"""MLflow Tracking и Registry через HTTP, без установки сервера в Airflow."""
import json
import os
import time

import httpx

SERVER = os.getenv('MLFLOW_TRACKING_URI', 'http://localhost:5000').rstrip('/')
NAME = 'commitsense'


def api(path, body, existing=False):
    response = httpx.post(f'{SERVER}/api/2.0/mlflow/{path}', json=body, timeout=30)
    if existing and response.is_error and response.json().get('error_code') == 'RESOURCE_ALREADY_EXISTS':
        return {}
    if response.is_error:
        raise RuntimeError(response.text[:500])
    return response.json()


def experiment():
    url = SERVER + '/api/2.0/mlflow/experiments/get-by-name'
    res = httpx.get(url, params={'experiment_name': NAME})
    if res.status_code == 404:
        return api('experiments/create', {'name': NAME})['experiment_id']
    res.raise_for_status()
    return res.json()['experiment']['experiment_id']


def now():
    return int(time.time() * 1000)


def record(report, template):
    params = report['params']
    info = api('runs/create', dict(experiment_id=experiment(), start_time=now(),
               run_name=report['variant'], tags=[
                   dict(key='mlflow.source.git.commit', value=params['commit']),
                   dict(key='eval_sha256', value=params['eval_sha256'])]))['run']['info']
    rid = info['run_id']
    report['run_id'] = rid
    report['artifact_uri'] = info['artifact_uri']
    try:
        api('runs/log-batch', dict(run_id=rid,
            params=[dict(key=k, value=str(v)) for k, v in params.items()],
            metrics=[dict(key=k, value=v, timestamp=now(), step=0)
                     for k, v in report['metrics'].items() if k != 'matrix']))
        path = info['artifact_uri'].removeprefix('mlflow-artifacts:/').strip('/')
        for filename, content in [('report.json', json.dumps(report, ensure_ascii=False, indent=2)),
                                  ('prompt/template.txt', template),
                                  ('prompt/config.json', json.dumps(params, indent=2))]:
            r = httpx.put(f'{SERVER}/api/2.0/mlflow-artifacts/artifacts/{path}/{filename}',
                          content=content.encode(), timeout=30)
            r.raise_for_status()
    except Exception:
        api('runs/update', dict(run_id=rid, status='FAILED', end_time=now()))
        raise
    api('runs/update', dict(run_id=rid, status='FINISHED', end_time=now()))


def register(report):
    name = NAME + '-prompt'
    api('registered-models/create', dict(name=name), existing=True)
    data = api('model-versions/create', dict(name=name, run_id=report['run_id'],
               source=report['artifact_uri'] + '/prompt',
               description='Шаблон и параметры генерации CommitSense'))
    return dict(name=name, version=data['model_version']['version'])
