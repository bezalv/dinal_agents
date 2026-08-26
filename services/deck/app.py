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
from pipeline.build import (  # noqa: E402
    build_deck, compose_spec, drop_engine_marks, finish_deck, prepare_spec,
)
from pipeline.placement import build_placements  # noqa: E402
from pipeline.vision import classify_image  # noqa: E402
from engine.measure import validate_spec  # noqa: E402

ARTIFACT_DIR = Path(
    os.environ.get("DECK_ARTIFACT_DIR", Path(tempfile.gettempdir()) / "dinal_deck_artifacts")
)
ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
ARTIFACT_TTL_SECONDS = int(os.environ.get("DECK_ARTIFACT_TTL_SECONDS", "3600"))
DOWNLOAD_TIMEOUT = int(os.environ.get("DECK_DOWNLOAD_TIMEOUT", "120"))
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
            result = build_deck(cleaned, photo_names, mode, out_pptx, str(work), usage)

            yield json.dumps(
                {
                    "done": True,
                    "artifact_id": artifact_id,
                    "byte_size": out_pptx.stat().st_size,
                    "slides": result["slides"],
                    "usage": usage,
                    "missing_photos": result["missing_photos"],
                    # Слайды, отданные упрощённо (CC-33): колода приходит целиком, а
                    # то, что движок не разложил, названо вслух.
                    "simplified": result.get("simplified", []),
                    # Мягкие дек-уровневые сигналы методологии (CC-07): для отчёта/лога, не ошибка.
                    "warnings": result.get("warnings", []),
                }
            ) + "\n"
        except Exception as exc:  # noqa: BLE001 — любую ошибку отдаём клиенту строкой
            yield json.dumps({"error": f"{type(exc).__name__}: {exc}"}) + "\n"
        finally:
            shutil.rmtree(work, ignore_errors=True)

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.post("/plan")
async def plan(req: Request):
    """CC-06 Фаза 3: extract -> vision (по некэшированным скринам) -> compose с раскладкой
    скринов -> предпросмотр. БЕЗ рендера: спека и раскладка уходят backend'у, сотрудник
    подтверждает/переставляет, потом backend зовёт /render с подтверждённой спекой.

    photos: [{url, filename, analysis?}] — analysis = кэш из Attachment.analysis (деньги
    не жжём повторно); нет — vision здесь (один вызов на картинку).

    NDJSON: {"stage": extract|analyze|compose} ... финал
    {"done": true, "spec", "placements", "unplaced", "analyses", "usage"}.
    """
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
        work = Path(tempfile.mkdtemp(prefix="dinal_plan_"))
        try:
            yield json.dumps({"stage": "extract"}) + "\n"
            if document:
                doc_path = work / Path(document["filename"]).name
                _download(document["url"], doc_path)
                raw_text = extract_text(str(doc_path))
            else:
                raw_text = text
            cleaned = clean(raw_text)

            usage: dict = {}
            analyses: dict = {}
            if photos:
                yield json.dumps({"stage": "analyze"}) + "\n"
                for photo in photos:
                    name = Path(photo["filename"]).name
                    if photo.get("analysis"):  # кэш backend'а — зрение не дёргаем
                        analyses[name] = photo["analysis"]
                        continue
                    dest = work / name
                    try:
                        _download(photo["url"], dest)
                    except Exception:  # noqa: BLE001 — недокачанный скрин не роняет план
                        analyses[name] = {"kind": "unrecognized", "topic": "не распознано",
                                          "numbers": [], "confidence": 0.0}
                        continue
                    analyses[name] = classify_image(str(dest), usage_out=usage)

            yield json.dumps({"stage": "compose"}) + "\n"
            spec = compose_spec(cleaned, [p["filename"] for p in photos], mode, usage,
                                shot_analyses=analyses or None)
            placements, unplaced = build_placements(spec, analyses)
            yield json.dumps({
                "done": True,
                "spec": spec,
                "placements": placements,
                "unplaced": unplaced,
                "analyses": analyses,
                "usage": usage,
            }, ensure_ascii=False) + "\n"
        except Exception as exc:  # noqa: BLE001 — любую ошибку отдаём клиенту строкой
            yield json.dumps({"error": f"{type(exc).__name__}: {exc}"}) + "\n"
        finally:
            shutil.rmtree(work, ignore_errors=True)

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.post("/render")
async def render_confirmed(req: Request):
    """CC-06 Фаза 3: подтверждённая сотрудником спека (shot-блоки расставлены) -> .pptx.

    Stateless: раскладку хранит backend (Message.pendingLayout), сюда приходит готовая
    спека + скрины по presigned URL. Послайдовые проверки/пересборка/ремонт — как в
    build_deck (спека могла перестать влезать после перестановок сотрудника).

    NDJSON: {"stage": "render"} ... {"done": true, artifact_id, byte_size, slides,
    usage, missing_photos, warnings}.
    """
    body = await req.json()
    mode = body.get("mode", "live")
    if mode not in ("live", "read"):
        raise HTTPException(422, "mode должен быть 'live' или 'read'.")
    spec = body.get("spec")
    if not spec or not isinstance(spec, dict) or not spec.get("slides"):
        raise HTTPException(422, "Нужна spec c непустым slides.")
    # Спека могла вернуться после прошлой сборки — со служебными пометками движка.
    # Их снимаем до проверки схемы: схема описывает контракт КОМПОЗИТОРА, а пометки
    # движок ставит себе сам и пересчитывает на каждом проходе.
    spec = drop_engine_marks(spec)
    try:
        validate_spec(spec)
    except ValueError as exc:
        raise HTTPException(422, f"spec не по контракту: {exc}")
    photos = body.get("photos") or []

    def stream():
        work = Path(tempfile.mkdtemp(prefix="dinal_render_"))
        try:
            _sweep_artifacts()
            for photo in photos:
                name = Path(photo["filename"]).name
                _download(photo["url"], work / name)

            yield json.dumps({"stage": "render"}) + "\n"
            usage: dict = {}
            artifact_id = uuid.uuid4().hex
            out_pptx = ARTIFACT_DIR / f"{artifact_id}.pptx"
            # Подтверждённая сотрудником спека приходит СЫРОЙ: роли и архетипы в неё
            # не проставлены (форму задаёт движок, CC-13 Ф2). Готовим её тем же шагом,
            # что и сквозная сборка, иначе рендер падает на отсутствующем `role`.
            result = finish_deck(prepare_spec(spec, str(work)), mode, out_pptx, str(work), usage)
            yield json.dumps({
                "done": True,
                "artifact_id": artifact_id,
                "byte_size": out_pptx.stat().st_size,
                "slides": result["slides"],
                "usage": usage,
                "missing_photos": result["missing_photos"],
                "simplified": result.get("simplified", []),
                "warnings": result.get("warnings", []),
            }, ensure_ascii=False) + "\n"
        except Exception as exc:  # noqa: BLE001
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
