FROM python:3.12-slim AS base
WORKDIR /project
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

FROM apache/airflow:2.10.5-python3.12 AS orchestration
COPY --from=base /usr/local/lib/python3.12/site-packages/ /deps/

FROM base AS api
COPY app app
COPY prompts prompts
COPY artifacts/replay.json artifacts/replay.json
COPY artifacts/release.json artifacts/release.json
EXPOSE 8000
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
