#!/usr/bin/env python3
"""
ДИНАЛ deck-service — внутренний генеративный презентатор (FastAPI).

Внутренний сервис: слушает только localhost, наружу не торчит, авторизации сотрудников
внутри нет — ходит сюда только backend монорепо.

Пайплайн (CC-04, генеративный движок): extract → clean → compose (LLM) → render (движок).
Никакого клонирования шаблона: каждый слайд рисуется с нуля из дизайн-кода ДИНАЛа, а
дизайн-код гарантируют проверки движка, роняющие сборку. Нарушение дизайн-кода на рендере
(`CompositionError`) — сигнал переразложить: ошибка уходит композитору в контекст ретрая.

POST /generate  (JSON):
    {
      "document": {"url": "...", "filename": "brief.docx"},   # ИЛИ "text"
      "text": "...",                                           # ИЛИ "document"
      "photos": [{"url": "...", "filename": "фото1.jpg"}],
      "mode": "live" | "read",
      "audience": "...", "length": "..."                       # опц., метаданные
    }
    document/photos качаются по presigned URL в work-dir ПО filename — чтобы матчинг
    image.source по basename работал неизменно.

    Ответ — NDJSON-стрим (по строке на этап):
      {"stage": "extract"}
      {"stage": "compose"}
      {"stage": "render"}
      {"done": true, "artifact_id": "...", "byte_size": N, "slides": N,
       "usage": {"prompt_tokens": N, "completion_tokens": N, "cost_rub": X},
       "missing_photos": ["..."]}
    При ошибке: {"error": "Тип: сообщение"}.

GET /artifact/{id}  -> raw .pptx (FileResponse), удаляется сразу после отдачи.
GET /health

Секреты (POLZA_API_KEY, POLZA_MODEL) — из services/deck/.env, НЕ из backend.
"""
import json
import os
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path

# The pipeline prints Cyrillic diagnostics. On Windows the console/file stream
# defaults to cp1251, so an out-of-codepage character raises UnicodeEncodeError
# and crashes /generate. Force UTF-8 (Linux already defaults to it).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

import requests
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from starlette.background import BackgroundTask

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE / "pipeline"))
from pipeline.extract import extract_text  # noqa: E402
from pipeline.clean import clean  # noqa: E402
from pipeline.compose import compose  # noqa: E402
from engine.render import render  # noqa: E402
from engine.brand import CompositionError  # noqa: E402

ARTIFACT_DIR = Path(
    os.environ.get("DECK_ARTIFACT_DIR", Path(tempfile.gettempdir()) / "dinal_deck_artifacts")
)
ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
ARTIFACT_TTL_SECONDS = int(os.environ.get("DECK_ARTIFACT_TTL_SECONDS", "3600"))
DOWNLOAD_TIMEOUT = int(os.environ.get("DECK_DOWNLOAD_TIMEOUT", "120"))
# Внешний retry: провал дизайн-кода на рендере -> переразложить композитором.
COMPOSE_RENDER_ATTEMPTS = int(os.environ.get("DECK_COMPOSE_ATTEMPTS", "2"))
PPTX_CT = "application/vnd.openxmlformats-officedocument.presentationml.presentation"

app = FastAPI(title="ДИНАЛ · deck-service")


def _sweep_artifacts():
    """Удалить брошенные артефакты старше TTL (backend не пришёл — иначе диск течёт)."""
    now = time.time()
    for p in ARTIFACT_DIR.glob("*.pptx"):
        try:
            if now - p.stat().st_mtime > ARTIFACT_TTL_SECONDS:
                p.unlink()
        except OSError:
            pass


def _safe_unlink(path: Path):
    try:
        path.unlink()
    except OSError:
        pass


def _download(url: str, dest: Path):
    resp = requests.get(url, timeout=DOWNLOAD_TIMEOUT, stream=True)
    if resp.status_code >= 300:
        raise RuntimeError(f"не скачался вход {dest.name}: HTTP {resp.status_code}")
    with open(dest, "wb") as out:
        for chunk in resp.iter_content(chunk_size=65536):
            out.write(chunk)


@app.get("/health")
def health():
    return {"ok": True, "engine": True}


def _compose_and_render(cleaned, photo_names, mode, out_pptx, work, usage):
    """Композитор -> движок с внешним ретраем: провал дизайн-кода уходит композитору
    в контекст (prior_error), он переразлагает; после исчерпания попыток — ошибка наверх."""
    work = Path(work)
    prior_error = None
    last_exc = None
    for attempt in range(1, COMPOSE_RENDER_ATTEMPTS + 1):
        spec = compose(cleaned, photos=photo_names, mode=mode,
                       prior_error=prior_error, usage_out=usage)
        (work / "spec.json").write_text(
            json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        try:
            return render(spec, out_pptx, photos_dir=str(work))
        except CompositionError as exc:
            last_exc = exc
            prior_error = str(exc)
    raise last_exc


@app.post("/generate")
async def generate(req: Request):
    body = await req.json()
    mode = body.get("mode", "live")
    if mode not in ("live", "read"):
        raise HTTPException(422, "mode должен быть 'live' или 'read'.")
    document = body.get("document")
    text = body.get("text")
    if bool(document) == bool(text):
        raise HTTPException(422, "Нужно ровно одно из document|text.")
    photos = body.get("photos") or []

    def stream():
        work = Path(tempfile.mkdtemp(prefix="dinal_"))
        try:
            _sweep_artifacts()
            photo_names = []
            for photo in photos:
                name = Path(photo["filename"]).name
                _download(photo["url"], work / name)
                photo_names.append(name)

            yield json.dumps({"stage": "extract"}) + "\n"
            if document:
                doc_path = work / Path(document["filename"]).name
                _download(document["url"], doc_path)
                raw_text = extract_text(str(doc_path))
            else:
                raw_text = text
            cleaned = clean(raw_text)

            yield json.dumps({"stage": "compose"}) + "\n"
            usage: dict = {}

            yield json.dumps({"stage": "render"}) + "\n"
            artifact_id = uuid.uuid4().hex
            out_pptx = ARTIFACT_DIR / f"{artifact_id}.pptx"
            result = _compose_and_render(cleaned, photo_names, mode, out_pptx, work, usage)

            yield json.dumps(
                {
                    "done": True,
                    "artifact_id": artifact_id,
                    "byte_size": out_pptx.stat().st_size,
                    "slides": result["slides"],
                    "usage": usage,
                    "missing_photos": result["missing_photos"],
                }
            ) + "\n"
        except Exception as exc:  # noqa: BLE001 — любую ошибку отдаём клиенту строкой
            yield json.dumps({"error": f"{type(exc).__name__}: {exc}"}) + "\n"
        finally:
            shutil.rmtree(work, ignore_errors=True)

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.get("/artifact/{artifact_id}")
def artifact(artifact_id: str):
    if not artifact_id.isalnum():
        raise HTTPException(400, "bad artifact id")
    path = ARTIFACT_DIR / f"{artifact_id}.pptx"
    if not path.is_file():
        raise HTTPException(404, "артефакт не найден или истёк")
    # Удаляем сразу после успешной отдачи (backend забрал — держать незачем).
    return FileResponse(
        path,
        media_type=PPTX_CT,
        filename="deck.pptx",
        background=BackgroundTask(_safe_unlink, path),
    )


if __name__ == "__main__":
    import uvicorn

    host = os.environ.get("DECK_HOST", "127.0.0.1")
    port = int(os.environ.get("DECK_PORT", "8787"))
    uvicorn.run(app, host=host, port=port)
