import hashlib
import json
import logging
import os
import re
import time
import uuid

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from pydantic import BaseModel, ConfigDict

from .model import MANIFEST, MODEL, PROMPT, ROOT, digest, generate

app = FastAPI(title="CommitSense")
MODE = os.getenv("MODE", "live")
is_selected = (MODEL, PROMPT) == (MANIFEST["params"]["model"], MANIFEST["params"]["prompt"])
RELEASE = os.getenv("RELEASE_ID") or (MANIFEST["release_id"] if is_selected else f"{MODEL}-{PROMPT}")
REPLAY = ROOT / "artifacts/replay.json"
log = logging.getLogger("uvicorn.error")
requests = Counter("commitsense_requests", "Prediction requests", ["status"])
latency = Histogram("commitsense_seconds", "Prediction time", buckets=(.1, .5, 1, 2, 5, 10, 30))
if MODE not in {"live", "replay"}:
    raise RuntimeError("Unknown MODE")


class Patch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diff: str


class Prediction(BaseModel):
    request_id: str
    release_id: str
    mode: str
    model: str
    prompt: str
    type: str
    title: str


def invalid(diff):
    if len(diff.encode("utf8")) > 12288:
        return 413
    if ("Binary files " in diff or "GIT binary patch" in diff or "\0" in diff
            or not re.search(r"^--- [^\n]+\n\+\+\+ [^\n]+\n@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@", diff, re.M)
            or not re.search(r"^[+-](?!\+\+ |-- )", diff, re.M)):
        return 422
    return None


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/version")
def version():
    return dict(release_id=RELEASE, model=MODEL, prompt=PROMPT, mode=MODE)


def replay():
    data = json.loads(REPLAY.read_text("utf8"))
    if (data["model"], data["prompt"]) != (MODEL, PROMPT):
        raise ValueError("Replay configuration mismatch")
    return data["answers"]


@app.get("/ready")
def ready():
    try:
        ok = bool(replay()) if MODE == "replay" else bool(digest(MODEL))
    except (ValueError, OSError, KeyError, httpx.HTTPError):
        ok = False
    return JSONResponse({"ready": ok}, status_code=200 if ok else 503)


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.middleware("http")
async def trace(request: Request, call_next):
    request.state.uid = uuid.uuid4().hex
    start = time.perf_counter()
    response = await call_next(request)
    seconds = time.perf_counter() - start
    response.headers["X-Request-ID"] = request.state.uid
    if request.url.path == "/predict":
        requests.labels(str(response.status_code)).inc()
        latency.observe(seconds)
        log.info(json.dumps(dict(version(), request_id=request.state.uid,
                                 status=response.status_code, seconds=round(seconds, 5),
                                 **getattr(request.state, "usage", {}))))
    return response


def error(request, code, detail):
    return JSONResponse(dict(version(), request_id=request.state.uid, detail=detail), status_code=code)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return error(request, 422, "Ожидается поле diff с текстом изменений")


@app.post("/predict", response_model=Prediction)
def predict(patch: Patch, request: Request):
    request.state.usage = {"input_chars": len(patch.diff)}
    if len(patch.diff.encode("utf8")) > 12288:
        return error(request, 413, "Превышен лимит 12 КиБ")
    diff = patch.diff.replace("\r\n", "\n")
    code = invalid(diff)
    if code:
        return error(request, code, "Превышен лимит 12 КиБ" if code == 413 else "Ожидается текстовый unified diff")
    try:
        if MODE == "replay":
            key = hashlib.sha256(diff.encode()).hexdigest()
            result = replay().get(key)
            if not result:
                return error(request, 404, "Нет сохранённого примера")
            label, title = result["type"], result["title"]
        else:
            label, description, count, tokens = generate(diff)
            request.state.usage.update(input_tokens=count, output_tokens=tokens)
            title = f"{label}: {description}"
    except httpx.TimeoutException:
        return error(request, 504, "Истекло время ожидания")
    except (httpx.HTTPError, OSError):
        return error(request, 503, "Модель недоступна")
    except (KeyError, ValueError, TypeError):
        return error(request, 502, "Неверный ответ модели")
    request.state.usage["output_chars"] = len(title)
    return dict(version(), request_id=request.state.uid, type=label, title=title)
