"""Ручной запуск одного DAG для live и демонстрации отказа."""
import os
from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.operators.bash import BashOperator

with DAG(
    'commitsense_release',
    start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
) as dag:
    previous = None
    for step in ['prepare', 'evaluate', 'validate', 'publish']:
        current = BashOperator(
            task_id=step,
            cwd='/project',
            env={'RUN_NAME': os.getenv('RUN_NAME', 'demo'),
                 'PYTHONPATH': '/deps:/project'},
            append_env=True,
            bash_command=f'python -m pipeline.cli {step} --run "$RUN_NAME"'
                         + (' --blocked' if os.getenv('BLOCKED') == '1' else ''),
            retries=1 if step == 'evaluate' else 0,
            retry_delay=timedelta(seconds=5),
        )
        if previous is not None:
            previous >> current
        previous = current
