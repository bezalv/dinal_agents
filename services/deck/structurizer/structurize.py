#!/usr/bin/env python3
"""
Структуризатор · часть 3 — LLM (Polza, OpenAI-совместимый API).

Очищенный текст сотрудника + mode (live/read) -> JSON-спека по schema/spec.schema.json.
Один вызов модели; невалидный JSON -> один повтор с текстом ошибки, затем ошибка наверх.
Транспорт по разделу «Реализация» промта: OpenAI-клиент, base_url Polza, POLZA_API_KEY,
системный промт role=system, текст+mode role=user, низкая температура.
"""
import json
import re
import sys
from pathlib import Path

from openai import OpenAI

sys.path.insert(0, str(Path(__file__).parent))
from config import get_api_key, get_model, get_base_url

import jsonschema

# base_url Polza — проверен живым GET /models (доки также упоминают api.polza.ai,
# но рабочий и подтверждённый — этот). Переопределяется через POLZA_BASE_URL.
DEFAULT_BASE_URL = "https://polza.ai/api/v1"

_ROOT = Path(__file__).resolve().parent.parent
_PROMPT_PATH = Path(__file__).with_name("structurizer_system_prompt.md")
_SCHEMA_PATH = _ROOT / "schema" / "spec.schema.json"


def load_system_prompt():
    """Промт без раздела «Реализация» (он помечен «для CC, не часть промта»)."""
    text = _PROMPT_PATH.read_text(encoding="utf-8")
    # отрезаем всё начиная с «## Реализация»
    idx = text.find("## Реализация")
    if idx != -1:
        text = text[:idx]
    return text.rstrip().rstrip("-").rstrip()


def load_schema():
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


def build_system(schema):
    """Промт + сам контракт схемы (иначе модель угадывает имена полей/лимиты)."""
    schema_block = json.dumps(schema, ensure_ascii=False, indent=2)
    return (
        load_system_prompt()
        + "\n\n## Контракт (JSON Schema)\n"
        + "Имена полей, обязательность и лимиты массивов (items ≤3, bullets ≤3, "
        + "columns ровно 2 и т.д.) — СТРОГО по этой схеме. Не придумывай и не "
        + "переименовывай поля. Возвращай только JSON по ней:\n\n```json\n"
        + schema_block
        + "\n```"
    )


def _client():
    base = get_base_url() or DEFAULT_BASE_URL
    return OpenAI(base_url=base, api_key=get_api_key())


def pick_model(client):
    """ID модели: POLZA_MODEL из env, иначе свежий anthropic/claude-sonnet-* из каталога."""
    forced = get_model()
    if forced:
        return forced
    ids = [m.id for m in client.models.list().data]
    sonnet = [i for i in ids if "anthropic" in i.lower() and "sonnet" in i.lower()]
    if not sonnet:
        raise RuntimeError("В каталоге Polza не найдено anthropic/*sonnet*. Задай POLZA_MODEL вручную.")

    def ver_key(mid):
        nums = re.findall(r"\d+(?:\.\d+)?", mid)
        return float(nums[-1]) if nums else 0.0

    return sorted(sonnet, key=ver_key)[-1]   # самая свежая версия


def _extract_json(content):
    """Достать JSON из ответа (на случай markdown-ограждений/обрамления)."""
    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```[a-zA-Z]*\n?|\n?```$", "", content).strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", content, re.DOTALL)   # от первой { до последней }
        if m:
            return json.loads(m.group(0))
        raise


def _user_message(cleaned_text, mode):
    return f"Режим (mode): {mode}\n\nТекст сотрудника:\n{cleaned_text}"


def _extract_usage(resp):
    """usage из ответа Polza. cost_rub — нестандартное поле, берём из сырого дампа."""
    try:
        usage = (resp.model_dump() or {}).get("usage") or {}
    except Exception:
        usage = {}
    return {
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "cost_rub": usage.get("cost_rub", usage.get("cost")),
    }


def _accumulate_usage(acc, resp):
    """Складываем usage по всем attempt — второй заход стоит денег ровно так же."""
    u = _extract_usage(resp)
    acc["prompt_tokens"] = (acc.get("prompt_tokens") or 0) + (u.get("prompt_tokens") or 0)
    acc["completion_tokens"] = (acc.get("completion_tokens") or 0) + (u.get("completion_tokens") or 0)
    if u.get("cost_rub") is not None:
        acc["cost_rub"] = (acc.get("cost_rub") or 0.0) + float(u["cost_rub"])


# --- Страж дословности: ни одно слово автора не должно пропасть/появиться ----
from collections import Counter


def _tokens(s):
    return re.findall(r"\w+", s.replace("**", "").lower(), re.UNICODE)


def _spec_strings(spec):
    acc = []
    def walk(o):
        if isinstance(o, str):
            acc.append(o)
        elif isinstance(o, dict):
            for k, v in o.items():
                if k != "layout":
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(spec)
    return " ".join(acc)


def verbatim_diff(author_text, spec):
    """Вернуть (missing, fabricated): пропавшие слова автора и слова, которых у него не было.
    Регистр игнорируем (кикеры бывают прописными). Идеал — оба пустые."""
    a = Counter(_tokens(author_text))
    g = Counter(_tokens(_spec_strings(spec)))
    missing = a - g
    fabricated = set(g) - set(a)
    return missing, fabricated


def structurize(cleaned_text, mode="live", model=None, verbose=True, usage_out=None):
    """Очищенный текст -> валидная спека (dict). Один повтор при невалидном JSON.

    usage_out — опциональный dict: если передан, туда аккумулируется usage Polza
    (prompt_tokens, completion_tokens, cost_rub) по ВСЕМ attempt, чтобы вызывающий
    (deck-service) отдал расход бэкенду. Сигнатура возврата не меняется."""
    if mode not in ("live", "read"):
        raise ValueError(f"mode должен быть 'live' или 'read', получено: {mode!r}")
    client = _client()
    model = model or pick_model(client)
    schema = load_schema()
    validator = jsonschema.Draft202012Validator(schema)
    system = build_system(schema)

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": _user_message(cleaned_text, mode)},
    ]
    if verbose:
        print(f"[structurize] модель={model}, mode={mode}, текст={len(cleaned_text)} симв")

    valid_spec = None
    for attempt in (1, 2):
        resp = client.chat.completions.create(
            model=model, messages=messages, temperature=0,
        )
        if usage_out is not None:
            _accumulate_usage(usage_out, resp)
        content = resp.choices[0].message.content

        problem = None
        spec = None
        try:
            spec = _extract_json(content)
        except (json.JSONDecodeError, ValueError) as e:
            problem = f"Ответ не разобрался как JSON: {e}"

        if spec is not None:                                  # 1) схема
            errors = sorted(validator.iter_errors(spec), key=lambda e: list(e.path))
            if errors:
                err_text = "\n".join(f"- {list(e.path)}: {e.message}" for e in errors[:15])
                problem = f"JSON не соответствует схеме:\n{err_text}"
            else:
                valid_spec = spec
                missing, fab = verbatim_diff(cleaned_text, spec)   # 2) дословность
                if not missing and not fab:
                    if verbose:
                        print(f"[structurize] OK с попытки {attempt}: {len(spec['slides'])} слайд(ов), дословность 100%")
                    return spec
                parts = ["Нарушена ДОСЛОВНОСТЬ (это важнее всего):"]
                if missing:
                    parts.append("пропали слова автора — верни их ДОСЛОВНО на место: "
                                 + ", ".join(f"{w}×{c}" for w, c in list(missing.items())[:30]))
                if fab:
                    parts.append("появились слова, которых НЕТ у автора — убери/замени на авторские: "
                                 + ", ".join(sorted(fab)[:30]))
                problem = "\n".join(parts)

        if attempt == 2:
            if valid_spec is not None:        # схема ок, но осталось расхождение дословности
                m, f = verbatim_diff(cleaned_text, valid_spec)
                if verbose:
                    print(f"[structurize] ВНИМАНИЕ: остаточная дословность — пропало {sum(m.values())} слов, лишних {len(f)}. Возвращаю как есть.")
                return valid_spec
            raise RuntimeError(f"Структуризатор вернул невалидный JSON дважды.\n{problem}\n\nОтвет:\n{content[:1500]}")

        if verbose:
            print(f"[structurize] попытка {attempt}: {problem[:160]} — повтор")
        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user", "content":
            f"{problem}\n\nВерни ТОЛЬКО исправленный JSON по схеме spec.schema.json, "
            f"без markdown-ограждений и пояснений. Сохрани все слова сотрудника дословно."})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from extract import extract_text
    from clean import clean
    path = sys.argv[1]
    mode = sys.argv[2] if len(sys.argv) > 2 else "live"
    spec = structurize(clean(extract_text(path)), mode=mode)
    print(json.dumps(spec, ensure_ascii=False, indent=2))
