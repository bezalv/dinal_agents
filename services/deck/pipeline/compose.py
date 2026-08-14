#!/usr/bin/env python3
"""
Композитор · LLM (Polza, OpenAI-совместимый).

Дословный текст сотрудника -> спека блоков по schema/spec.schema.json. Композитор —
РЕЖИССЁР: решает визуальную форму (доминанта / воздух / ритм / разбивка на слайды), но
НЕ переписывает слова. Модель пиновая — `anthropic/claude-sonnet-4.5` (как структуризатор),
без сетевого GET /models.

Ретраи (2 попытки), и КАЖДЫЙ раз причина уходит модели в контекст следующего промпта:
- невалидный JSON / несоответствие схеме -> текст ошибки;
- потеряны слова автора (страж дословности) -> список пропавших слов;
- НАРУШЕНИЕ ДИЗАЙН-КОДА на рендере (`prior_error`, п.2 Сани) -> точная ошибка Canvas
  («слайд 3 перегружен на 67px — раздели»), чтобы модель переразложила, а не мельчила.
"""
import json
import re
import sys
from pathlib import Path

from openai import OpenAI

import jsonschema

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import get_api_key, get_model, get_base_url  # noqa: E402
from evidence import confirmed_in_text  # noqa: E402
from verbatim import verbatim_diff, collect_author_text  # noqa: E402

# base_url Polza — как в CC-03 (проверен живым GET /models в той сессии).
DEFAULT_BASE_URL = "https://polza.ai/api/v1"
# Пин композитора: без сетевого выбора модели (осознанное решение — см. ТЗ CC-04).
DEFAULT_MODEL = "anthropic/claude-sonnet-4.5"

_ROOT = Path(__file__).resolve().parent.parent
_PROMPT_PATH = _ROOT / "compose_system_prompt.md"
_PLAN_PROMPT_PATH = _ROOT / "plan_system_prompt.md"
_SCHEMA_PATH = _ROOT / "schema" / "spec.schema.json"
_OUTLINE_SCHEMA_PATH = _ROOT / "schema" / "outline.schema.json"


def load_system_prompt():
    return _PROMPT_PATH.read_text(encoding="utf-8").rstrip()


def load_plan_system_prompt():
    return _PLAN_PROMPT_PATH.read_text(encoding="utf-8").rstrip()


def load_schema():
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


def load_outline_schema():
    return json.loads(_OUTLINE_SCHEMA_PATH.read_text(encoding="utf-8"))


def build_system(schema):
    """Промпт + сам контракт схемы (иначе модель угадывает имена полей/лимиты)."""
    schema_block = json.dumps(schema, ensure_ascii=False, indent=2)
    return (
        load_system_prompt()
        + "\n\n## Контракт (JSON Schema)\n"
        + "Имена полей, обязательность, enum-ы ролей и лимиты — СТРОГО по этой схеме. "
        + "Не придумывай и не переименовывай поля. Возвращай только JSON по ней:\n\n"
        + "```json\n" + schema_block + "\n```"
    )


def build_plan_system(outline_schema):
    """Промпт планировщика (Фаза A) + контракт схемы плана."""
    schema_block = json.dumps(outline_schema, ensure_ascii=False, indent=2)
    return (
        load_plan_system_prompt()
        + "\n\n## Контракт плана (JSON Schema)\n"
        + "Возвращай только JSON строго по этой схеме, без markdown-ограждений:\n\n"
        + "```json\n" + schema_block + "\n```"
    )


# Композиция целой колоды — самый долгий вызов в пайплайне: на вход идёт весь документ,
# на выходе JSON на два десятка слайдов. На методичке (7 тыс. знаков, 18 слайдов) прогон
# рвался с APITimeoutError на дефолте SDK: соединение живёт минуты, и любой разрыв по
# дороге убивал всю сборку. Явный потолок и повтор — чтобы разрыв стоил повтора, а не
# всей работы.
REQUEST_TIMEOUT = 300.0
ATTEMPTS = 2


def _client():
    base = get_base_url() or DEFAULT_BASE_URL
    return OpenAI(base_url=base, api_key=get_api_key(),
                  timeout=REQUEST_TIMEOUT, max_retries=ATTEMPTS)


def _pick_model(model):
    return model or get_model() or DEFAULT_MODEL


def _extract_json(content):
    """Достать JSON из ответа (на случай markdown-ограждений/обрамления)."""
    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```[a-zA-Z]*\n?|\n?```$", "", content).strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", content, re.DOTALL)
        if m:
            return json.loads(m.group(0))
        raise


def _format_shot_analyses(shot_analyses):
    lines = []
    for name, a in shot_analyses.items():
        if not a or a.get("kind") == "unrecognized":
            continue  # нераспознанные скрины композитору не предлагаем — уйдут в unplaced
        nums = ", ".join(a.get("numbers", [])) or "числа не различимы"
        lines.append(f"- {name}: [{a.get('kind')}] {a.get('topic', '')} · числа: {nums}")
    return "\n".join(lines)


def _user_message(text, mode, photos, prior_error, outline=None, shot_analyses=None):
    parts = [f"Режим (mode): {mode}"]
    if shot_analyses:
        described = _format_shot_analyses(shot_analyses)
        if described:
            # CC-06: скрины описаны ЗРЕНИЕМ (имена файлов мусорные — матчить только по
            # содержимому разбора). Композитор ставит их на слайды-доказательства.
            parts.append(
                "Приложенные СКРИНШОТЫ-доказательства (разобраны зрением; имена файлов "
                "бессмысленны — выбирай ТОЛЬКО по теме/числам разбора):\n" + described + "\n\n"
                "Правила размещения:\n"
                "- Каждому слайду, чей тезис ДОКАЗЫВАЕТСЯ скрином (совпадает тема или число), "
                "поставь блок `shot` с region:\"right\" (текст слайда слева, span 5-6) и "
                "`source` = ТОЧНОЕ имя файла из списка.\n"
                "- Имена файлов — ЛЮБОЙ мусор (таймстампы, кириллица, случайные символы), "
                "смысла в них НЕТ. Копируй имя ПОСИМВОЛЬНО из списка выше. НИКОГДА не "
                "придумывай имя «по образцу» других файлов — несуществующее имя = потерянный скрин.\n"
                "- Одна картинка — максимум на ОДИН слайд. Не дублируй.\n"
                "- Идеального совпадения нет — ставь наиболее близкую (лучшая догадка), но "
                "НЕ выдумывай связь для скринов, которым честно нет места: их просто не вставляй.\n"
                "- `caption` — короткая подпись-навигация («скриншот: дашборд “Реанимировано”»), "
                "сочиняется тобой как eyebrow.\n"
                "- Текст слайда при этом дословный; скрин — вставка-пруф, не замена слов."
            )
        # CC-22: числа, которые есть И на экране, И в тексте сотрудника. Только они вправе
        # подняться в типографику слайда — правило дословности живёт в промпте, а перечень
        # считает код (pipeline/evidence.py).
        confirmed = confirmed_in_text(text, shot_analyses)
        if confirmed:
            values = ", ".join(item["value"] for item in confirmed)
            parts.append("Числа, подтверждённые приложенными скриншотами: " + values + ".")
    if outline:
        # Фаза A уже спроектировала нарратив: заголовки всех слайдов + тип каждого + единый
        # грамматический стиль. Вёрстка (Фаза B) СЛЕДУЕТ плану: та же последовательность и
        # заголовки, дословный текст автора раскладывается под них. Заголовки плана —
        # формулировки тем (навигация), но авторские СЛОВА в содержимом не теряй.
        plan_block = json.dumps(outline, ensure_ascii=False, indent=2)
        parts.append(
            "План колоды (Фаза A) — СЛЕДУЙ ему: та же последовательность слайдов и заголовки, "
            "тот же грамматический стиль. Разложи дословный текст автора под эти заголовки, "
            "выбирая раскладку/доминанту/тип блоков под указанный тип слайда:\n"
            "```json\n" + plan_block + "\n```"
        )
    if photos:
        names = ", ".join(Path(p).name for p in photos)
        parts.append(f"Приложенные фото (используй ТОЛЬКО эти имена в image.source): {names}")
    else:
        parts.append("Приложенных фото нет — image не использовать.")
    if prior_error:
        # п.2 Сани: точная причина провала прошлой сборки идёт в контекст, чтобы модель
        # переразложила контент, а не воспроизвела ту же ошибку.
        parts.append(
            "ВНИМАНИЕ: прошлая сборка упала на нарушении дизайн-кода. Устрани причину "
            "(разбей перегруженный слайд, усиль доминанту, добавь воздух):\n" + prior_error
        )
    parts.append("Текст сотрудника (раскладывай ДОСЛОВНО):\n" + text)
    return "\n\n".join(parts)


def _extract_usage(resp):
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
    u = _extract_usage(resp)
    acc["prompt_tokens"] = (acc.get("prompt_tokens") or 0) + (u.get("prompt_tokens") or 0)
    acc["completion_tokens"] = (acc.get("completion_tokens") or 0) + (u.get("completion_tokens") or 0)
    if u.get("cost_rub") is not None:
        acc["cost_rub"] = (acc.get("cost_rub") or 0.0) + float(u["cost_rub"])


def _verbatim_problem(text, spec):
    """Если потеряны слова автора — вернуть текст-претензию для ретрая, иначе None.
    Фабрикация — мягкий сигнал (морфология шумит); гейт держим на пропаже слов."""
    missing, fabricated = verbatim_diff(text, spec)
    if not missing and not fabricated:
        return None
    parts = ["Нарушена ДОСЛОВНОСТЬ (это важнее верстки):"]
    if missing:
        parts.append("пропали слова автора — верни их ДОСЛОВНО на место: "
                     + ", ".join(f"{w}×{c}" for w, c in list(missing.items())[:30]))
    if fabricated:
        parts.append("появились слова, которых НЕТ у автора — убери/замени на авторские: "
                     + ", ".join(sorted(fabricated)[:30]))
    return "\n".join(parts), bool(missing)


def plan_outline(text, mode="live", model=None, usage_out=None, verbose=False):
    """Фаза A — нарратив ДО вёрстки: план заголовков всех слайдов + тип каждого + стиль.

    Отдельный (дешёвый — короткий вывод) вызов LLM. Возвращает валидный по outline.schema.json
    dict `{style, slides:[{title,type}]}`. 2 попытки, причина невалида уходит в контекст (как
    compose). usage_out (если dict) копит usage Polza. Не глушит ошибки — падение ловит
    вызывающий (build_deck деградирует к однофазному compose)."""
    if mode not in ("live", "read"):
        raise ValueError(f"mode должен быть 'live' или 'read', получено: {mode!r}")
    client = _client()
    model = _pick_model(model)
    schema = load_outline_schema()
    validator = jsonschema.Draft202012Validator(schema)
    system = build_plan_system(schema)

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Режим (mode): {mode}\n\nТекст сотрудника:\n{text}"},
    ]
    if verbose:
        print(f"[plan] модель={model}, mode={mode}, текст={len(text)} симв")

    for attempt in (1, 2):
        resp = client.chat.completions.create(model=model, messages=messages, temperature=0)
        if usage_out is not None:
            _accumulate_usage(usage_out, resp)
        content = resp.choices[0].message.content

        problem = None
        outline = None
        try:
            outline = _extract_json(content)
        except (json.JSONDecodeError, ValueError) as e:
            problem = f"Ответ не разобрался как JSON: {e}"

        if outline is not None:
            errors = sorted(validator.iter_errors(outline), key=lambda e: list(e.path))
            if errors:
                err_text = "\n".join(f"- {list(e.path)}: {e.message}" for e in errors[:12])
                problem = f"План не соответствует схеме:\n{err_text}"
            else:
                if verbose:
                    print(f"[plan] OK с попытки {attempt}: {len(outline['slides'])} слайд(ов), "
                          f"стиль={outline['style']}")
                return outline

        if attempt == 2:
            raise RuntimeError(f"Планировщик вернул невалидный JSON дважды.\n{problem}")

        if verbose:
            print(f"[plan] попытка {attempt}: {problem[:160]} — повтор")
        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user", "content":
            f"{problem}\n\nВерни ТОЛЬКО исправленный JSON по схеме плана, без пояснений."})


def compose(text, photos=None, mode="live", prior_error=None, model=None,
            usage_out=None, verbose=False, outline=None, shot_analyses=None):
    """Дословный текст -> валидная спека (dict). 2 попытки; причина провала — в контекст.

    prior_error — ошибка Canvas из ПРЕДЫДУЩЕГО рендера (внешний retry в app.py): движок
    упал на дизайн-коде, композитор должен переразложить. outline (Фаза A, опц.) — план
    заголовков/типов, которому вёрстка следует; None — однофазный режим (совместимость).
    shot_analyses (CC-06, опц.) — {имя_файла: analysis} vision-разборов скринов: композитор
    ставит их на слайды-доказательства блоками `shot` (по содержимому, не по имени).
    usage_out (если dict) копит usage Polza по всем попыткам."""
    if mode not in ("live", "read"):
        raise ValueError(f"mode должен быть 'live' или 'read', получено: {mode!r}")
    client = _client()
    model = _pick_model(model)
    schema = load_schema()
    validator = jsonschema.Draft202012Validator(schema)
    system = build_system(schema)

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": _user_message(text, mode, photos, prior_error, outline,
                                                  shot_analyses)},
    ]
    if verbose:
        print(f"[compose] модель={model}, mode={mode}, текст={len(text)} симв, "
              f"prior_error={'да' if prior_error else 'нет'}")

    valid_spec = None
    for attempt in (1, 2):
        resp = client.chat.completions.create(model=model, messages=messages, temperature=0)
        if usage_out is not None:
            _accumulate_usage(usage_out, resp)
        content = resp.choices[0].message.content

        problem = None
        spec = None
        try:
            spec = _extract_json(content)
        except (json.JSONDecodeError, ValueError) as e:
            problem = f"Ответ не разобрался как JSON: {e}"

        if spec is not None:
            errors = sorted(validator.iter_errors(spec), key=lambda e: list(e.path))
            if errors:
                err_text = "\n".join(f"- {list(e.path)}: {e.message}" for e in errors[:15])
                problem = f"JSON не соответствует схеме:\n{err_text}"
            else:
                valid_spec = spec
                vb = _verbatim_problem(text, spec)
                if vb is None:
                    if verbose:
                        print(f"[compose] OK с попытки {attempt}: {len(spec['slides'])} слайд(ов)")
                    return spec
                problem, _ = vb

        if attempt == 2:
            if valid_spec is not None:
                # Схема ок, но осталось расхождение дословности — возвращаем как есть
                # (морфология/предлоги шумят; жёсткий фейл сжёг бы job зря, как в CC-03).
                if verbose:
                    print("[compose] ВНИМАНИЕ: остаточная дословность — возвращаю валидную спеку.")
                return valid_spec
            # Schema salvage (CC-12 Ф0): одна ошибка в ОДНОМ блоке из девяноста не должна
            # убивать весь job. Если спека разобралась как JSON и её ошибки локализованы в
            # НЕОБЯЗАТЕЛЬНЫХ полях, эти поля вырезаются на затронутых слайдах — слайд
            # деградирует в базовую раскладку, но колода собирается. Худший исход — вчерашнее
            # качество, а не смерть прогона.
            if spec is not None:
                salvaged = _salvage_spec(spec, validator, verbose=verbose)
                if salvaged is not None:
                    return salvaged
            raise RuntimeError(
                f"Композитор вернул невалидный JSON дважды.\n{problem}\n\nОтвет:\n{content[:1500]}"
            )

        if verbose:
            print(f"[compose] попытка {attempt}: {problem[:160]} — повтор")
        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user", "content":
            f"{problem}\n\nВерни ТОЛЬКО исправленный JSON по схеме, без markdown-ограждений "
            f"и пояснений. Сохрани все слова сотрудника дословно."})


# Необязательные поля, которые можно СНЯТЬ, чтобы спасти колоду (CC-12 Ф0).
# Обязательные поля (type/text/items/role/bg/anchor/blocks) не трогаем никогда: их
# удаление — это потеря слов автора либо заведомо невалидная спека.
_SALVAGEABLE_SLIDE_KEYS = ("mark",)
_SALVAGEABLE_BLOCK_KEYS = ("accent", "col", "span", "gap", "color", "region", "height",
                           "focus", "bleed", "mode", "caption", "width")


def _salvage_spec(spec, validator, verbose=False):
    """Снять необязательные поля с НЕВАЛИДНЫХ мест и вернуть спеку, если она стала валидной.

    Возвращает None, если спасти не удалось (тогда вызывающий честно падает).
    """
    import copy as _copy

    salvaged = _copy.deepcopy(spec)
    slides = salvaged.get("slides")
    if not isinstance(slides, list) or not slides:
        return None

    # Слайды, к которым относятся ошибки схемы (путь вида ['slides', 3, 'blocks', 1, ...]).
    touched = set()
    for err in validator.iter_errors(salvaged):
        path = list(err.path)
        if len(path) >= 2 and path[0] == "slides" and isinstance(path[1], int):
            touched.add(path[1])
    if not touched:
        return None

    for idx in touched:
        if idx >= len(slides) or not isinstance(slides[idx], dict):
            continue
        slide = slides[idx]
        for key in _SALVAGEABLE_SLIDE_KEYS:
            slide.pop(key, None)
        for block in slide.get("blocks", []):
            if isinstance(block, dict):
                for key in _SALVAGEABLE_BLOCK_KEYS:
                    block.pop(key, None)

    if any(validator.iter_errors(salvaged)):
        return None
    if verbose:
        print(f"[compose] schema salvage: сняты необязательные поля на слайдах "
              f"{sorted(i + 1 for i in touched)} — колода спасена вместо падения job")
    return salvaged


def _recompose_user_message(slide_spec, error, deck_context, index, total):
    parts = [
        f"Пересобери слайд {index}/{total}. Движок ОТВЕРГ твою прошлую раскладку — "
        f"нарушен дизайн-код:\n" + error,
        "Устрани причину, НЕ переписывая слова, в таком ПОРЯДКЕ:\n"
        "1) СНАЧАЛА компактнее на ОДНОМ слайде: служебные поля (Цель/Продукт/Проверка) собери "
        "в блок `fields` (метка+текст) вместо абзацев/карточек, понизь роль крупного заголовка "
        "(hero→display→h1→h2→h3) и ужми gap перед/после заголовка, добавь воздух. Малый перелёт "
        "(до ~50px) почти всегда лечится ЗДЕСЬ, ролью заголовка и отступами, без разбивки.\n"
        "2) Если это ОБЗОРНАЯ КАРТА `steps`: убери отдельный крупный `heading` — название раздела "
        "перенеси в `eyebrow` (номер шага сам доминанта; заголовок рядом и переполняет слайд, и ломает "
        "доминанту — 60px против 40px). Если шагов >5 — раздели на ДВЕ карты (1–5 и 6–10), каждая "
        "`eyebrow` + `steps`.\n"
        "3) Если контента честно на два слайда — раздели ОСМЫСЛЕННО 50/50 (например «что+цель» / "
        "«продукт+проверка»), повтори заголовок-якорь, обе половины самодостаточны.\n"
        "4) НЕ оставляй сироту: одинокая «Проверка»/хвост на почти пустом слайде — это осколок, "
        "движок его тоже отвергнет. Остальные слайды колоды не трогаются.",
    ]
    if deck_context:
        parts.append("Контекст колоды (держи единый ритм, не выпадай из стиля):\n" + deck_context)
    parts.append(
        "Верни ТОЛЬКО JSON, без markdown: ЛИБО один слайд-объект {bg, anchor, blocks}, "
        "ЛИБО массив из ДВУХ слайдов [{...}, {...}], если разбиваешь. Тот же ДОСЛОВНЫЙ текст "
        "сотрудника целиком (при разбивке — распредели по двум слайдам, ничего не потеряв).\n"
        "Текущий слайд:\n" + json.dumps(slide_spec, ensure_ascii=False)
    )
    return "\n\n".join(parts)


def _slide_schema_errors(validator, slides):
    return sorted(validator.iter_errors({"slides": slides}), key=lambda e: list(e.path))


def _as_slide_list(parsed):
    """Ответ пересборки -> список слайдов. Принимаем объект, массив или обёртку {slides:[...]}."""
    if isinstance(parsed, dict):
        if "slides" in parsed:
            return list(parsed["slides"])
        return [parsed]
    if isinstance(parsed, list):
        return parsed
    raise ValueError("ожидался слайд-объект или массив слайдов")


def recompose_slide(slide_spec, error, deck_context="", index=1, total=1, mode="live",
                    model=None, usage_out=None, verbose=False):
    """Пересобрать упавший слайд, сохранив его дословный текст. Возвращает СПИСОК из 1–2 слайдов.

    Причина провала (`error` — ошибка Canvas) уходит модели в контекст. Плотный слайд, не
    влезающий в дизайн-код при любой раскладке, модель может РАЗБИТЬ на два — тогда список из
    двух слайдов, и `build_deck` вклеит их на место (соседи целы). Проверяем схему и дословность
    ОБЪЕДИНЁННОГО текста возвращённых слайдов (слова автора этого слайда не теряются). 2 попытки.
    """
    client = _client()
    model = _pick_model(model)
    schema = load_schema()
    validator = jsonschema.Draft202012Validator(schema)
    system = build_system(schema)
    author_text = collect_author_text({"slides": [slide_spec]})

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": _recompose_user_message(slide_spec, error, deck_context, index, total)},
    ]

    valid_slides = None
    for attempt in (1, 2):
        resp = client.chat.completions.create(model=model, messages=messages, temperature=0)
        if usage_out is not None:
            _accumulate_usage(usage_out, resp)
        content = resp.choices[0].message.content

        problem = None
        slides = None
        try:
            slides = _as_slide_list(_extract_json(content))
        except (json.JSONDecodeError, ValueError, KeyError, IndexError) as e:
            problem = f"Ответ не разобрался как слайд(ы): {e}"

        if slides is not None:
            errors = _slide_schema_errors(validator, slides)
            if errors:
                err_text = "\n".join(f"- {list(e.path)}: {e.message}" for e in errors[:12])
                problem = f"JSON слайда(ов) не соответствует схеме:\n{err_text}"
            else:
                valid_slides = slides
                missing, _ = verbatim_diff(author_text, {"slides": slides})
                if not missing:
                    return slides
                problem = ("Нарушена ДОСЛОВНОСТЬ — верни пропавшие слова автора: "
                           + ", ".join(f"{w}×{c}" for w, c in list(missing.items())[:20]))

        if attempt == 2:
            if valid_slides is not None:
                return valid_slides
            raise RuntimeError(f"Пересборка слайда вернула невалидный JSON дважды.\n{problem}")

        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user", "content":
            f"{problem}\n\nВерни ТОЛЬКО исправленный JSON (слайд или массив 1–2 слайдов), "
            f"дословно сохранив текст."})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from extract import extract_text
    from clean import clean
    path = sys.argv[1]
    mode = sys.argv[2] if len(sys.argv) > 2 else "live"
    spec = compose(clean(extract_text(path)), mode=mode, verbose=True)
    print(json.dumps(spec, ensure_ascii=False, indent=2))
