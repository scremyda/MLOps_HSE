import json
import os
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parents[1]
URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
MANIFEST = json.loads((ROOT / "artifacts/release.json").read_text("utf8"))
MODEL = os.getenv("MODEL") or MANIFEST["params"]["model"]
PROMPT = os.getenv("PROMPT") or MANIFEST["params"]["prompt"]
OPTIONS = {"temperature": 0, "seed": 42, "num_ctx": 8192, "num_predict": 128}
TIMEOUT = float(os.getenv("TIMEOUT", "30"))


class Answer(BaseModel):
    model_config = ConfigDict(extra='forbid')
    type: Literal['feat', 'fix', 'refactor', 'docs', 'test']
    description: str


def prompt(name):
    if name not in {"v1", "v2"}:
        raise ValueError("Unknown prompt")
    return (ROOT / "prompts" / f"{name}.txt").read_text("utf8")


def digest(name):
    response = httpx.get(URL + "/api/tags", timeout=5)
    response.raise_for_status()
    return next((m["digest"] for m in response.json()["models"] if m["name"] == name), None)


def settings(name):
    payload = {"model": name, "stream": False, "options": OPTIONS, "keep_alive": "10m"}
    if name.startswith(("qwen3:", "qwen3.5:")):
        payload["think"] = False
    return payload


def warmup(name=MODEL):
    response = httpx.post(URL + '/api/generate', json={
        **settings(name), 'prompt': 'Reply OK'}, timeout=300)
    response.raise_for_status()


def generate(diff, model=MODEL, version=PROMPT):
    response = httpx.post(URL + "/api/generate", json={
        **settings(model), "system": prompt(version), "prompt": diff,
        "format": Answer.model_json_schema(), "truncate": False
    }, timeout=TIMEOUT)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or data.get("done_reason") == "length":
        raise ValueError("Incomplete response")
    answer = Answer.model_validate_json(data.get("response", ""))
    desc = answer.description.strip()
    if not desc or not desc.isprintable() or len(desc) + len(answer.type) + 2 > 72:
        raise ValueError("Invalid title")
    if data.get("prompt_eval_count", 0) >= OPTIONS["num_ctx"] - OPTIONS["num_predict"]:
        raise ValueError("Context limit")
    return answer.type, desc, data.get("prompt_eval_count"), data.get("eval_count")
