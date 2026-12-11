from airflow.models import DagBag

bag = DagBag('/project/dags', include_examples=False)
assert not bag.import_errors, bag.import_errors
dag = bag.dags['commitsense_release']
assert {t.task_id: t.downstream_task_ids for t in dag.tasks} == {
    'prepare': {'evaluate'}, 'evaluate': {'validate'},
    'validate': {'publish'}, 'publish': set()
}
print('prepare -> evaluate -> validate -> publish')
