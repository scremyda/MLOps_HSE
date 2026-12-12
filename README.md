# CommitSense

Локальный сервис предлагает разработчику заголовок коммита по выводу `git diff --cached`. Он принимает текст патча, определяет тип изменения и формирует сообщение в стиле Conventional Commits. Разработчик проверяет заголовок и сам выполняет коммит. У сервиса нет доступа к репозиторию.

**Путь А — локальная LLM.** На 15 учебных правках выбранная Qwen2.5-Coder 14B верно определила 14 типов. На примере c15 она неверно назвала тест новой функцией. Это ограничение важно учитывать перед использованием.

[Паспорт](project_passport.md) · [Сравнение ответов](eval/results.md) · [Проверочные примеры](eval/cases.jsonl) · [Проверки CI](https://github.com/scremyda/MLOps_HSE/actions)

## Быстрая проверка без GPU

Нужны Git, Python 3.12 и Docker Desktop с Linux-контейнерами и Compose v2.30 или новее. Команды ниже для Bash в Ubuntu или WSL 2, запускать из корня клона. Если в Ubuntu доступен только `python3`, замените им `python`. В Windows можно использовать `py -3.12`. Для проверки сохранённых ответов достаточно Docker и стандартной библиотеки Python.

```bash
git clone https://github.com/scremyda/MLOps_HSE.git
cd MLOps_HSE
docker network inspect commitsense >/dev/null 2>&1 || docker network create commitsense
MODE=replay docker compose up --build -d api
python tests/smoke.py
python scripts/demo.py
```

В режиме `replay` сервис ищет сохранённый ответ по SHA-256 учебного патча. Незнакомый патч получает 404. Эти ответы получены в реальном эксперименте. Прогон replay проверяет интеграцию, его время не учитывается при оценке модели. В PowerShell вместо префикса `MODE=replay` задайте `$env:MODE='replay'` и перед работой с GPU смените значение на `live`.

Откройте [Swagger](http://127.0.0.1:8000/docs). Скопируйте в POST /predict JSON из примера ниже или выполните команду.

```bash
curl -s http://127.0.0.1:8000/predict -H 'Content-Type: application/json' -d '{"diff":"diff --git a/export.py b/export.py\n--- a/export.py\n+++ b/export.py\n@@ -1,1 +1,1 @@\n-FORMATS = [\"csv\"]\n+FORMATS = [\"csv\", \"json\"]\n"}'
```

Пример результата из [проверки выпуска](artifacts/rollback.jsonl).

```json
{"request_id":"39f61abc49c84fc78e7b3ee19aad6df2","release_id":"cs-5a08178f9c","mode":"live","model":"qwen2.5-coder:14b","prompt":"v2","type":"feat","title":"feat: добавить экспорт в формат JSON"}
```

## Запуск на GPU

Для реального запуска использовались Windows, WSL 2, Docker Desktop и RTX 5070 Ti с 16 ГиБ. Требуются доступ к NVIDIA GPU в Docker и свободное место для образов и весов. Обе модели Q4_K_M занимают около 13,7 ГБ на диске. Для одного сервиса хватит 14B. Для эксперимента понадобятся обе.

```bash
docker compose up -d ollama
docker compose exec ollama ollama pull qwen2.5-coder:14b
docker compose exec ollama ollama pull qwen2.5-coder:7b
docker compose exec ollama ollama run qwen2.5-coder:14b "Ответь OK"
MODE=live docker compose up -d --build api
python tests/smoke.py
docker compose exec ollama ollama ps
```

Теги моделей могут измениться. Сверьте ID в `ollama list` с [паспортом](project_passport.md). Прогрев отделён от измерений. При первом старте модели времени может понадобиться больше, чем заданный в API тайм-аут 30 секунд. Если получен 504, дождитесь загрузки в `ollama ps` и повторите запрос.

Для работы с локальными изменениями установите консольную команду в виртуальное окружение. Сам CLI использует только стандартную библиотеку.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
git diff --cached | commitsense
```

Без установки CLI можно выполнить `git diff --cached | python -m cli.commitsense` из этого проекта. Внешний адрес API задаётся через COMMITSENSE_URL. По умолчанию это localhost. Не отправляйте секреты и персональные данные. Регламент работы с изменениями команды остаётся на стороне разработчика.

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

FastAPI и pipeline используют общий адаптер. При публикации сохраняются промпт и параметры модели. Оператор переносит проверенный комплект в сервис явной командой. У API нет зависимости от доступности MLflow или Airflow.

| Маршрут | Назначение |
|---|---|
| POST /predict | Поле diff, текстовый unified diff до 12 КиБ. Выход содержит type, title, модель, промпт, режим и идентификаторы |
| GET /health | Процесс запущен |
| GET /ready | Модель доступна в Ollama или загружен комплект replay |
| GET /version | Версия выпуска и настройки |
| GET /metrics | Счётчики и гистограмма времени ответов |

Пустой ввод, бинарный файл или отсутствие обязательных строк патча дают 422, превышение размера — 413. Проверка формата поверхностная. Невалидный ответ модели даёт 502, отсутствие модели — 503, тайм-аут — 504. В live нет автоматического перехода на сохранённые ответы.

## Эксперименты и выпуск

Сначала запустите Ollama и получите обе модели. Выполните из чистого рабочего дерева. Имя запуска выбирайте новое для каждого независимого измерения.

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

Последняя команда должна завершиться ошибкой на validate. Проверьте, что в `work/outage01` есть blocked.json и нет release.json. Это управляемый сценарий недоступности модели. Повтор успешной команды с тем же RUN_NAME повторно использует результаты, если входы не изменились. Новый RUN_NAME запускает генерацию заново.

В PowerShell задайте `$env:GIT_SHA=git rev-parse HEAD` и `$env:RUN_NAME='experiment01'`. Для сценария отказа задайте новое имя и `$env:BLOCKED='1'`, затем верните `'0'`.

Откройте [MLflow](http://127.0.0.1:5050), эксперимент commitsense. Запуски содержат параметры, метрики, матрицу ошибок и файл промпта. В Models найдите commitsense-prompt и связанный run. SQLite и артефакты находятся в томе Docker. После чистого клонирования история появляется только после повторного эксперимента. Сохранённые результаты исходного запуска доступны в [artifacts](artifacts).

Для пошагового выполнения вместо DAG используйте те же команды из контейнера. Переменные GIT_SHA и RUN_NAME задаются как выше.

```bash
for step in prepare evaluate validate publish; do
  docker compose run --rm --entrypoint python -w /project -e PYTHONPATH=/deps:/project airflow -m pipeline.cli "$step" --run "$RUN_NAME" || break
done
```

1. prepare проверяет состав выборки, сохраняет SHA-256, версии и параметры.
2. evaluate прогревает каждую конфигурацию, записывает 3 отчёта и 3 запуска MLflow.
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

[GitHub Actions](.github/workflows/ci.yml) повторяет проверки на push и pull request и запускает Docker smoke-test без GPU. Для замены учебного выпуска после нового успешного прогона выполните `python -m pipeline.release --export work/experiment01` в рабочей ветке. Эта команда обновляет сохранённые отчёты и replay. Перед публикацией согласуйте MODEL, PROMPT, RELEASE_ID и тег образа в Compose с новым манифестом и обновите документацию.

## Наблюдение и восстановление

```bash
docker compose up -d prometheus
python scripts/demo.py
docker compose logs --tail 30 api
curl -s http://127.0.0.1:8000/metrics
```

В [Prometheus](http://127.0.0.1:9090) запросите `commitsense_requests_total` или `histogram_quantile(0.95, sum by (le) (rate(commitsense_seconds_bucket[5m])))`. При трёх последовательных 503 проверьте /ready, логи Ollama и доступность модели. Найдите конкретный запрос по request_id. Восстановите соединение и повторите smoke-test. Превышение p95 10 с на прогретой модели требует проверки загрузки GPU и длины патчей.

Для наблюдения за качеством сопоставляйте добровольные исправления типа с request_id без записи кода. При пяти исправлениях из последних 20 размеченных запросов повторите eval. Если обратной связи нет, опирайтесь на контрольную выборку. При провале порогов верните предыдущую совместимую конфигурацию.

```bash
python scripts/switch.py selected
python scripts/switch.py previous
python scripts/switch.py selected
```

Команды проверяют отчёты и digest установленной модели, переключают конфигурацию и выполняют smoke-test. Если запуск не удался, восстанавливают последний успешный комплект из work/active.json. Для показанного выпуска previous выбирает 14B с промптом v1. Это откат конфигурации внутри одного приложения. Для отката кода сохраните предыдущий образ и его параметры. [Результат проверки](artifacts/rollback.jsonl).

Остановить стек можно командой `docker compose --profile gpu --profile monitoring --profile training down`. Не удаляйте тома с моделями и экспериментами.
