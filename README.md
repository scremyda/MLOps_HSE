# CommitSense

Итоговый проект по дисциплине «Жизненный цикл ML/LLM-моделей» · НИУ ВШЭ

**Белозеров Дмитрий Сергеевич**

CommitSense читает изменения из `git diff --cached` и предлагает заголовок коммита на русском языке. Например, если в список форматов экспорта добавили JSON, сервис предложит `feat: добавить формат json в список поддерживаемых`.

Модель работает локально через Ollama (путь А). Сервис получает только текст изменений. Разработчик проверяет заголовок и сам создаёт коммит.

[Паспорт проекта](project_passport.md) · [Результаты эксперимента](eval/results.md) · [Проверочные примеры](eval/cases.jsonl) · [GitHub Actions](https://github.com/scremyda/MLOps_HSE/actions)

## Сравнение моделей

На RTX 5070 Ti проверил пять локальных моделей. На Qwen2.5-Coder 14B дополнительно сравнил две версии промпта. Все шесть запусков выполнены на Ollama 0.30.0 с одним набором патчей.

| Модель | Промпт | Верно определён тип | Macro-F1 | p95 после прогрева | Видеопамять |
|---|---|---:|---:|---:|---:|
| qwen2.5-coder:7b | v1 | 13 из 15 | 0,865 | 0,427 с | 5,10 ГиБ |
| qwen2.5-coder:14b | v1 | 14 из 15 | 0,931 | 0,632 с | 10,13 ГиБ |
| qwen2.5-coder:14b | v2 | 14 из 15 | 0,931 | 0,486 с | 10,13 ГиБ |
| qwen3:8b | v2 | 13 из 15 | 0,843 | 0,368 с | 6,26 ГиБ |
| **qwen3:14b** | v2 | 15 из 15 | 1,000 | 0,616 с | 10,08 ГиБ |
| qwen3.5:9b | v2 | 14 из 15 | 0,931 | 0,581 с | 6,22 ГиБ |

Для сервиса выбран **qwen3:14b с промптом v2**. Только Qwen3 14B верно определила тип всех 15 изменений. Qwen3.5 9B ошиблась один раз и заняла на 3,86 ГиБ меньше видеопамяти. При равном Macro-F1 выбирается меньший p95. На 15 патчах p95 равен самому медленному ответу, поэтому разницу в скорости стоит перепроверить на большей выборке.

[Разбор ошибок и проверка инструкции в комментарии](eval/results.md) · [Предыдущий выпуск](artifacts/previous/results.md)

## Быстрая проверка без GPU

Для проверки нужны Git, Docker Desktop с Linux-контейнерами, Docker Compose 2.30+ и Python 3.12. Скачивать веса моделей не нужно.

Команды рассчитаны на Bash в Ubuntu или WSL 2. Если в системе доступен только `python3`, используйте его вместо `python`.

```bash
git clone https://github.com/scremyda/MLOps_HSE.git
cd MLOps_HSE
docker network inspect commitsense >/dev/null 2>&1 || docker network create commitsense
MODE=replay docker compose up --build -d api
python tests/smoke.py
python scripts/demo.py
```

В режиме `replay` сервис возвращает сохранённые ответы модели для учебных примеров. Для незнакомого патча он вернёт 404. Время ответа в этом режиме в таблицу не входит.

В PowerShell перед запуском задайте `$env:MODE='replay'` и выполните `docker compose up --build -d api`. Перед запуском на GPU задайте `$env:MODE='live'`.

Откройте [Swagger](http://127.0.0.1:8000/docs). Скопируйте в POST /predict JSON из примера ниже или выполните команду.

```bash
curl -s http://127.0.0.1:8000/predict -H 'Content-Type: application/json' -d '{"diff":"diff --git a/export.py b/export.py\n--- a/export.py\n+++ b/export.py\n@@ -1,1 +1,1 @@\n-FORMATS = [\"csv\"]\n+FORMATS = [\"csv\", \"json\"]\n"}'
```

Пример ответа [работающей модели](artifacts/rollback.jsonl). При запуске без GPU поле `mode` будет равно `replay`.

```json
{
  "request_id": "ca6071547ba04201a739ba2a106bd376",
  "release_id": "cs-b9b81ae957",
  "mode": "live",
  "model": "qwen3:14b",
  "prompt": "v2",
  "type": "feat",
  "title": "feat: добавить формат json в список поддерживаемых"
}
```

## Запуск на GPU

Эксперимент проводился на Windows с WSL 2, Docker Desktop и RTX 5070 Ti с 16 ГиБ видеопамяти. Убедитесь, что Docker видит видеокарту NVIDIA. Для работы сервиса достаточно скачать выбранную модель. Полный эксперимент требует около 35 ГБ для весов. В видеопамять модели загружаются по очереди.

```bash
docker compose up -d ollama
docker compose exec ollama ollama pull qwen3:14b
MODE=live docker compose up -d --build api
docker compose exec -T api python -c "from app.model import warmup; warmup()"
python tests/smoke.py
docker compose exec ollama ollama ps
```

Чтобы попробовать другую загруженную модель без изменения выпуска, задайте параметры при запуске API в Bash.

```bash
MODE=live MODEL=qwen3.5:9b PROMPT=v2 docker compose up -d api
docker compose exec -T api python -c "from app.model import warmup; warmup()"
python tests/smoke.py
MODE=live docker compose up -d api
docker compose exec -T api python -c "from app.model import warmup; warmup()"
```

Последние две команды возвращают конфигурацию из манифеста. Теги моделей могут измениться. Сверьте ID в `ollama list` с [паспортом](project_passport.md). Прогрев отделён от измерений. При первом старте модели времени может понадобиться больше, чем заданный в API тайм-аут 30 секунд. Если получен 504, дождитесь загрузки в `ollama ps` и повторите запрос.

Для работы с локальными изменениями установите консольную команду в виртуальное окружение. Сам CLI использует только стандартную библиотеку.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
git diff --cached | commitsense
```

Без установки CLI выполните `git diff --cached | python -m cli.commitsense` из корня проекта. По умолчанию клиент обращается к localhost. Другой адрес можно задать через `COMMITSENSE_URL`. Не отправляйте патчи с секретами и персональными данными.

## Как устроен проект

```mermaid
flowchart LR
    Git[Git diff] --> API[FastAPI]
    API --> Adapter[Адаптер модели]
    Adapter --> Ollama[Ollama]
    API --> Metrics[Prometheus]
    Cases[JSONL] --> Prepare
    subgraph Airflow
      Prepare --> Evaluate --> Validate --> Publish
    end
    Evaluate --> Adapter
    Evaluate --> MLflow[MLflow Tracking]
    Publish --> Registry[MLflow Registry]
    Registry -. проверенный промпт .-> API
```

API и скрипт оценки обращаются к модели через один адаптер. После проверки в MLflow сохраняются промпт и параметры генерации. Сервис можно запускать отдельно от MLflow и Airflow.

| Маршрут | Назначение |
|---|---|
| POST /predict | Поле diff, текстовый unified diff до 12 КиБ. Выход содержит type, title, модель, промпт, режим и идентификаторы |
| GET /health | Процесс запущен |
| GET /ready | Модель доступна в Ollama или загружен комплект replay |
| GET /version | Версия выпуска и настройки |
| GET /metrics | Счётчики и гистограмма времени ответов |

Пустой ввод, бинарный файл или отсутствие обязательных строк патча дают 422, превышение размера — 413. Проверка формата поверхностная. Невалидный ответ модели даёт 502, отсутствие модели — 503, тайм-аут — 504. В live нет автоматического перехода на сохранённые ответы.

## Эксперименты и выпуск

Запустите Ollama и загрузите все пять моделей.

```bash
docker compose up -d ollama
for model in qwen2.5-coder:7b qwen2.5-coder:14b qwen3:8b qwen3:14b qwen3.5:9b; do
  docker compose exec -T ollama ollama pull "$model"
done
```

Перед экспериментом проверьте, что все изменения сохранены в Git. Для каждого нового эксперимента выберите уникальное имя `RUN_NAME`.

```bash
docker compose up -d mlflow
docker compose build airflow
export AIRFLOW_UID=$(id -u)
export GIT_SHA=$(git rev-parse HEAD)
export RUN_NAME=experiment01
docker compose run --rm airflow
docker compose run --rm airflow
RUN_NAME=outage01 BLOCKED=1 docker compose run --rm airflow
```

Второй запуск с тем же `RUN_NAME` использует сохранённые результаты, если входы не изменились. Новое имя запускает генерацию заново.

Последняя команда имитирует сбой модели и должна остановиться на шаге `validate`. В каталоге `work/outage01` должен появиться `blocked.json`. Файл `release.json` при этом не создаётся.

В PowerShell задайте `$env:GIT_SHA=git rev-parse HEAD` и `$env:RUN_NAME='experiment01'`. Для сценария отказа задайте новое имя и `$env:BLOCKED='1'`, затем верните `'0'`.

Откройте [MLflow](http://127.0.0.1:5050), эксперимент commitsense. Запуски содержат параметры, метрики, матрицу ошибок и файл промпта. В Models найдите commitsense-prompt и связанный run. SQLite и артефакты находятся в томе Docker. После чистого клонирования история появляется только после повторного эксперимента. Сохранённые результаты исходного запуска доступны в [artifacts](artifacts).

Для пошагового выполнения вместо DAG используйте те же команды из контейнера. Переменные GIT_SHA и RUN_NAME задаются как выше.

```bash
for step in prepare evaluate validate publish; do
  docker compose run --rm --entrypoint python -w /project -e PYTHONPATH=/deps:/project airflow -m pipeline.cli "$step" --run "$RUN_NAME" || break
done
```

1. prepare проверяет состав выборки, сохраняет SHA-256, версии и параметры.
2. evaluate прогревает каждую конфигурацию, записывает 6 отчётов и 6 запусков MLflow.
3. validate пересчитывает показатели, проверяет полноту и принимает решение по [правилам](eval/rubric.md). При одинаковом macro-F1 выбирается меньший p95.
4. publish повторно сверяет решение с отчётами, регистрирует промпт и создаёт release.json.

## Тесты и CI

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python -m pipeline.release
docker compose build airflow
docker run --rm --entrypoint python -v "$PWD:/project" -w /project commitsense-airflow tests/check_dag.py
```

[GitHub Actions](.github/workflows/ci.yml) повторяет проверки на push и pull request и запускает Docker smoke-test без GPU. Для замены учебного выпуска после нового успешного прогона выполните `python -m pipeline.release --export work/experiment01` в рабочей ветке. Эта команда обновляет сохранённые отчёты и replay. По умолчанию API читает модель, промпт и версию из artifacts/release.json. После экспорта пересоберите API и обновите документацию.

## Наблюдение и восстановление

```bash
docker compose up -d prometheus
python scripts/demo.py
docker compose logs --tail 30 api
curl -s http://127.0.0.1:8000/metrics
```

В [Prometheus](http://127.0.0.1:9090) доступны два запроса для диагностики.

- `commitsense_requests_total` показывает число запросов по HTTP-статусам.
- `histogram_quantile(0.95, sum by (le) (rate(commitsense_seconds_bucket[5m])))` показывает p95 за последние пять минут.

После трёх ответов 503 подряд проверьте `/ready` и логи Ollama. Найдите запрос по `request_id`, восстановите соединение и повторите smoke-test. Если p95 на прогретой модели превышает 10 секунд, проверьте загрузку GPU и длину патчей.

Для наблюдения за качеством сопоставляйте добровольные исправления типа с request_id без записи кода. При пяти исправлениях из последних 20 размеченных запросов повторите eval. Если обратной связи нет, опирайтесь на контрольную выборку. При провале порогов верните предыдущую совместимую конфигурацию.

```bash
python scripts/switch.py selected
python scripts/switch.py previous
python scripts/switch.py selected
```

Команды проверяют отчёты и digest установленной модели, переключают конфигурацию и выполняют smoke-test. Если запуск не удался, восстанавливают последний успешный комплект из work/active.json. Для показанного выпуска previous выбирает Qwen2.5-Coder 14B с промптом v2 из архива. Для отката скачайте и эту модель. Это откат конфигурации внутри одного приложения. Для отката кода сохраните предыдущий образ и его параметры. [Результат проверки](artifacts/rollback.jsonl).

Остановить стек можно командой `docker compose --profile gpu --profile monitoring --profile training down`. Не удаляйте тома с моделями и экспериментами.
