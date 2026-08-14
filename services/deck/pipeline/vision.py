#!/usr/bin/env python3
"""
Vision-классификация приложенных изображений (CC-06 Фаза 2).

Сотрудник кидает скрины с мусорными именами — матчинг по имени негоден. Мультимодальная
модель СМОТРИТ на картинку и возвращает структурный разбор:
    { "kind": dashboard|crm|chart|photo|other|unrecognized,
      "topic": тема одной фразой, "numbers": [ключевые числа/подписи], "confidence": 0..1 }
Зеркало contracts/attachmentAnalysisSchema (Zod) — держать синхронно.

Пин модели: `google/gemini-2.5-flash` — выбрана probe'ом GET /models в CC-04-сессии
(мультимодальная, дешёвая, читает числа/подписи с дашбордов). Probe повторно НЕ гонять.
Эскалация, если плохо читает Bitrix: `google/gemini-2.5-pro` / `openai/gpt-4o` (одна строка).
Композитор остаётся на `anthropic/claude-sonnet-4.5` — это разные пины.

Устойчивость (деньги и живучесть):
- битый/нечитаемый файл -> `unrecognized`, confidence 0 — БЕЗ сетевого вызова, не роняет;
- невалидный JSON от модели -> retry с причиной в контексте (как compose), 2 попытки;
- обе попытки мимо -> честный `unrecognized` fallback (картинка уйдёт в «не размещённые»,
  прогон жив). Кэш результата — на стороне backend (Attachment.analysis), не здесь.
"""
import base64
import json
import re
import sys
from pathlib import Path

from openai import OpenAI

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import get_api_key, get_base_url  # noqa: E402

DEFAULT_BASE_URL = "https://polza.ai/api/v1"
# Пин зрения (НЕ композитора). Переопределение — POLZA_VISION_MODEL.
DEFAULT_VISION_MODEL = "google/gemini-2.5-flash"

ANALYSIS_KINDS = {"dashboard", "crm", "chart", "photo", "other", "unrecognized"}

UNRECOGNIZED = {"kind": "unrecognized", "topic": "не распознано", "numbers": [], "confidence": 0.0}

_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}

_SYSTEM = """Ты классифицируешь скриншот/фото для деловой презентации. Верни ТОЛЬКО JSON:
{"kind": "dashboard"|"crm"|"chart"|"photo"|"other", "topic": "тема одной фразой по-русски",
 "numbers": ["ключевые числа/суммы/подписи, различимые на картинке"], "confidence": 0..1}
- kind: dashboard — панель метрик/графиков; crm — интерфейс CRM (сделки, карточки, чаты);
  chart — одиночный график/диаграмма; photo — фотография объекта/людей; other — прочее.
- topic: что именно показано, конкретно («дашборд возврата отказов, реанимировано 1 132 269 ₽»),
  а не общими словами.
- numbers: главные различимые числа С ЕДИНИЦАМИ как на экране (суммы, проценты, штуки).
  Не различимы — пустой список.
- confidence: насколько уверен в разборе (мутный/обрезанный скрин — ниже).
Без markdown-ограждений и пояснений — только JSON."""


# Разбор скриншота — картинка в запросе, ответ идёт дольше текстового (см. критик).
REQUEST_TIMEOUT = 120.0
ATTEMPTS = 2


def _client():
    return OpenAI(base_url=get_base_url() or DEFAULT_BASE_URL, api_key=get_api_key(),
                  timeout=REQUEST_TIMEOUT, max_retries=ATTEMPTS)


def _pick_model(model):
    import os
    return model or os.environ.get("POLZA_VISION_MODEL") or DEFAULT_VISION_MODEL


def _extract_json(content):
    content = (content or "").strip()
    if content.startswith("```"):
        content = re.sub(r"^```[a-zA-Z]*\n?|\n?```$", "", content).strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", content, re.DOTALL)
        if m:
            return json.loads(m.group(0))
        raise


def _validate(analysis):
    """Проверить форму разбора (зеркало attachmentAnalysisSchema). Вернуть текст претензии или None."""
    if not isinstance(analysis, dict):
        return "ожидался JSON-объект"
    kind = analysis.get("kind")
    if kind not in ANALYSIS_KINDS:
        return f"kind должен быть одним из {sorted(ANALYSIS_KINDS)}, получено {kind!r}"
    if not isinstance(analysis.get("topic"), str) or not analysis["topic"].strip():
        return "topic — непустая строка"
    numbers = analysis.get("numbers")
    if not isinstance(numbers, list) or not all(isinstance(x, str) for x in numbers):
        return "numbers — список строк"
    conf = analysis.get("confidence")
    if not isinstance(conf, (int, float)) or not (0 <= conf <= 1):
        return "confidence — число 0..1"
    return None


def _normalize(analysis):
    return {
        "kind": analysis["kind"],
        "topic": analysis["topic"].strip(),
        "numbers": [x.strip() for x in analysis["numbers"] if x.strip()],
        "confidence": float(analysis["confidence"]),
    }


def _data_uri(path):
    """Файл -> data-uri. Битый/нечитаемый/неизвестный формат -> None (unrecognized без сети)."""
    p = Path(path)
    mime = _MIME.get(p.suffix.lower())
    if mime is None or not p.is_file():
        return None
    try:
        raw = p.read_bytes()
        # лёгкая проверка целостности: PIL открывает заголовок (не декодирует целиком)
        from PIL import Image
        import io
        Image.open(io.BytesIO(raw)).verify()
    except Exception:  # noqa: BLE001 — любая порча файла = unrecognized, не краш
        return None
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def _extract_usage(resp):
    try:
        usage = (resp.model_dump() or {}).get("usage") or {}
    except Exception:
        usage = {}
    return usage


def _accumulate_usage(acc, resp):
    u = _extract_usage(resp)
    acc["prompt_tokens"] = (acc.get("prompt_tokens") or 0) + (u.get("prompt_tokens") or 0)
    acc["completion_tokens"] = (acc.get("completion_tokens") or 0) + (u.get("completion_tokens") or 0)
    cost = u.get("cost_rub", u.get("cost"))
    if cost is not None:
        acc["cost_rub"] = (acc.get("cost_rub") or 0.0) + float(cost)


def classify_image(path, model=None, usage_out=None, verbose=False):
    """Разобрать одну картинку -> analysis dict. НИКОГДА не кидает из-за контента:
    битый файл или несговорчивая модель -> unrecognized fallback (прогон жив)."""
    uri = _data_uri(path)
    if uri is None:
        if verbose:
            print(f"[vision] {Path(path).name}: файл не читается — unrecognized без сети")
        return dict(UNRECOGNIZED)

    client = _client()
    model = _pick_model(model)
    messages = [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": [
            {"type": "text", "text": "Разбери картинку. Только JSON."},
            {"type": "image_url", "image_url": {"url": uri}},
        ]},
    ]
    if verbose:
        print(f"[vision] {Path(path).name}: модель={model}")

    for attempt in (1, 2):
        resp = client.chat.completions.create(model=model, messages=messages, temperature=0)
        if usage_out is not None:
            _accumulate_usage(usage_out, resp)
        content = resp.choices[0].message.content

        problem = None
        try:
            analysis = _extract_json(content)
        except (json.JSONDecodeError, ValueError) as e:
            problem = f"не JSON: {e}"
            analysis = None
        if analysis is not None:
            problem = _validate(analysis)
            if problem is None:
                result = _normalize(analysis)
                if verbose:
                    print(f"[vision] {Path(path).name}: {result['kind']} · "
                          f"{result['topic'][:50]} · conf={result['confidence']}")
                return result

        if attempt == 2:
            if verbose:
                print(f"[vision] {Path(path).name}: модель не дала валидный разбор — unrecognized")
            return dict(UNRECOGNIZED)
        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user", "content":
            f"Ответ невалиден ({problem}). Верни ТОЛЬКО исправленный JSON по формату."})


def classify_images(paths, model=None, usage_out=None, verbose=False):
    """Пачка картинок -> {имя_файла: analysis}. Один vision-вызов на картинку."""
    return {Path(p).name: classify_image(p, model=model, usage_out=usage_out, verbose=verbose)
            for p in paths}
