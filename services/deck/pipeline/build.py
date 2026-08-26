#!/usr/bin/env python3
"""
Сборка колоды с ПЕР-СЛАЙДОВЫМ ретраем (CC-05).

Прошлая механика (CC-04) роняла рендер всей колоды при провале ОДНОГО слайда и
рекомпоновывала весь дек — на длинных колодах это лотерея (перепаковка одного слайда
двигала другой). Слайды независимы по вертикали (каждый — свой холст), поэтому чиним
владеющий слой: полный compose один раз, затем послайдовая проверка; упавший слайд
пересобирается В ИЗОЛЯЦИИ (`recompose_slide`, текст ошибки Canvas в контексте), соседние
не трогаются. После N неудач по слайду — честный `DeckBuildError` с указанием слайда.
"""
import json
from pathlib import Path

from engine.measure import deck_warnings, validate_spec

from .archetype import assign_archetypes
from .form import apply_form
from .compose import compose, plan_outline, recompose_slide
from .numfmt import format_numbers_in_spec
from .repair import RepairFailed, repair_slide
from .webbuild import render_deck

# Сколько РАУНДОВ пересборки колода переживает, прежде чем сборка признаётся неудачной.
# Раунд = подготовка + сборка в браузере + правка непоместившихся. Два — потому что
# бесплатные ходы (перебор раскладок, ремонт) отрабатывают внутри каждого раунда, и до
# третьего захода к модели доходит только то, что не лечится в принципе.
PER_SLIDE_ATTEMPTS = 2


class DeckBuildError(Exception):
    """Слайд не удалось разложить в дизайн-код за отведённые попытки."""


def _deck_context(slides):
    """Короткий конспект колоды для промпта пересборки — чтобы слайд не выпал из ритма."""
    lines = []
    for i, s in enumerate(slides, 1):
        head = ""
        for b in s["blocks"]:
            if b["type"] in ("heading", "number"):
                head = b.get("text", "")
                break
            if b["type"] == "eyebrow" and not head:
                head = b.get("text", "")
        lines.append(f"{i}. фон {s.get('bg', 'light')} — {head[:40]}")
    return "\n".join(lines)


def _dump(debug_dir, name, obj):
    if debug_dir:
        Path(debug_dir, name).write_text(
            json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def compose_spec(cleaned, photo_names, mode, usage, debug_dir=None, shot_analyses=None,
                 photos_dir=None):
    """Фазы A+B композитора -> отформатированная валидная спека (БЕЗ рендера).

    Вынесено из build_deck для CC-06: `/plan` собирает спеку и раскладку скринов,
    рендер идёт ПОЗЖЕ отдельным шагом после подтверждения сотрудником.
    """
    # Фаза A (CC-07) — нарратив ДО вёрстки: план заголовков+типов. Деградация: если план
    # не удался, НЕ теряем весь job — верстаем однофазно (outline=None), как до CC-07.
    outline = None
    try:
        outline = plan_outline(cleaned, mode=mode, usage_out=usage)
        _dump(debug_dir, "plan.json", outline)
    except Exception as exc:  # noqa: BLE001 — Фаза A необязательна, деградируем осознанно
        print(f"[build] Фаза A (план) не удалась, верстаю однофазно: {exc}")

    # Фаза B — вёрстка по плану (или однофазно при outline=None).
    spec = compose(cleaned, photos=photo_names, mode=mode, usage_out=usage, outline=outline,
                   shot_analyses=shot_analyses)
    _dump(debug_dir, "base_spec.json", spec)  # сохранить ДО валидации — не потерять при падении
    # Происхождение картинки знает только тот, у кого на руках разборы зрения (CC-33).
    spec = mark_chart_origin(spec, shot_analyses)
    spec = prepare_spec(spec, photos_dir, debug_dir)
    validate_spec(spec)  # схема всей колоды — один раз
    return spec


# Пометки, которые движок ставит себе сам во время сборки. Спека композитора их не
# содержит, схема о них не знает, и на повторном проходе они пересчитываются.
ENGINE_MARKS = ("_notch", "_spread", "_kpi_role")


def drop_engine_marks(spec):
    """Снять служебные пометки прошлой сборки со слайдов и блоков (спека не мутируется)."""
    out = json.loads(json.dumps(spec))
    for slide in out.get("slides", []):
        for mark in ENGINE_MARKS:
            slide.pop(mark, None)
        for block in slide.get("blocks", []):
            for mark in ENGINE_MARKS:
                block.pop(mark, None)
    return out


def mark_chart_origin(spec, analyses):
    """Пометить картинки, которые являются ИСТОЧНИКОМ чисел слайда (CC-33).

    Правило CC-25 («рядом есть число -> скриншот доказывает его и подаётся скромно»)
    писалось про снимки интерфейса: там число в тексте и скрин — независимые свидетельства,
    и мелкая улика рядом с крупной цифрой честна. С диаграммой всё наоборот: числа слайда
    СПИСАНЫ с неё, и подавать её мелко значит прятать единственный источник — ровно это
    случилось на аналитике О.К.Н.А. (CC-32), где `kpi_row` из графика делал сам график
    уликой.

    Признак строится из двух фактов, а не из догадки: зрение разобрало картинку как
    диаграмму И её числа встречаются в тексте слайда.
    """
    from .placement import _slide_text

    out = json.loads(json.dumps(spec))
    for slide in out.get("slides", []):
        numbers = _numbers_of(_slide_text(slide))
        for block in slide.get("blocks", []):
            if block.get("type") != "shot":
                continue
            analysis = (analyses or {}).get(block.get("source")) or {}
            if analysis.get("kind") != "chart":
                continue
            shown = set()
            for value in analysis.get("numbers", []):
                shown |= _numbers_of(value)
            block["origin"] = "chart" if len(shown & numbers) >= _ORIGIN_MATCHES else "screen"
    return out


# Сколько чисел должно совпасть, чтобы связь «эти цифры взяты отсюда» считалась
# доказанной. Одного мало: год «2024» встречается на половине слайдов любого отчёта.
_ORIGIN_MATCHES = 2


def _numbers_of(text):
    """Числа текста в сравнимом виде: «57,6» и «57.6» — одно и то же число.

    Разряды ищем ШАБЛОНОМ, а не чисткой пробелов: пробел внутри «1 132 269» и пробел
    между «2024 57,6» — один и тот же символ, и глобальная чистка склеивает соседние
    числа в одно несуществующее.

    Короткие числа берём тоже (в аналитике величины именно такие: «32», «−6»), а от
    случайного совпадения защищаемся порогом на КОЛИЧЕСТВО совпавших.
    """
    import re
    # Группа разрядов засчитывается, только если за ней НЕ идёт цифра: иначе
    # «32 2024» читается как разрядное «32 202» с хвостом, и число выдумывается.
    grouped = r"\d{1,3}(?:[\s\u00a0\u202f]\d{3})+(?!\d)"
    plain = r"\d+(?:[.,]\d+)?"
    found = set()
    for match in re.finditer(grouped + "|" + plain, str(text or "")):
        value = re.sub(r"[\s\u00a0\u202f]", "", match.group())
        found.add(value.replace(",", "."))
    return found


def prepare_spec(spec, photos_dir=None, debug_dir=None):
    """Сырая спека композитора -> спека, готовая к рендеру: числа, форма, архетипы.

    ОБЯЗАТЕЛЬНЫЙ шаг для ЛЮБОГО пути к рендеру, а не только для сквозной сборки. После
    CC-13 Ф2 модель не присылает `role` — кегли назначает движок, — поэтому спека без
    этого шага физически неполна. Путь `/render` (подтверждённая сотрудником раскладка)
    его пропускал и падал с `KeyError: 'role'` на живой колоде из восемнадцати слайдов:
    сборка доходила до конца планирования, тратила деньги и обрывалась у самой цели.

    Шаги идемпотентны — повторный вызов на уже подготовленной спеке ничего не меняет.
    """
    # Служебные пометки прошлой сборки снимаем первыми. Их ставит сам движок по замеру
    # (выемка под знак, растянутая зона, ступень KPI), и на новом проходе они обязаны
    # вычислиться заново: колода могла стать длиннее, а скрин — переехать. Заодно это
    # снимает вопрос «спека после сборки не проходит схему входа» — служебных полей
    # схема не знает и знать не должна.
    spec = drop_engine_marks(spec)

    # Типографика чисел (CC-07) ДО валидации/рендера: движковые чеки видят финальный текст
    # и его ширину. Цифры вне сверки дословности — страж не задет (см. numfmt / test_numfmt).
    spec = format_numbers_in_spec(spec)

    # ФОРМА (CC-13 Ф2): кегли, ритм фонов и сетка — решение ДВИЖКА, не модели. Шаг стоит
    # до архетипов, потому что выбор архетипа читает роли (кегль KPI, потолок заголовка).
    # `taken` — сколько полей формы модель прислала по старой привычке: прямая метрика
    # того, усвоен ли новый контракт промптом.
    spec, taken = apply_form(spec, photos_dir or ".")
    if any(taken.values()):
        print(f"[form] модель прислала поля формы (движок их не читает): "
              f"{ {k: v for k, v in taken.items() if v} }")
    _dump(debug_dir, "form_taken.json", taken)

    # Композиционные архетипы (CC-12 Ф4) — ПОСЛЕ типографики: выбор смотрит на финальный
    # текст и его реальную ширину. Каждый кандидат проверяется движком локально, поэтому
    # шаг бесплатный и не может ухудшить слайд: не легло — остаётся сегодняшний поток.
    spec, choices = assign_archetypes(spec, photos_dir=photos_dir or ".")
    _dump(debug_dir, "archetypes.json", [c.as_row() for c in choices])
    _dump(debug_dir, "spec_with_archetypes.json", spec)
    return spec


# Блоки, которые переживают упрощение: слова автора и его же служебные метки. Всё
# остальное (медиа, ряды данных, карточки) требует раскладки — а именно она и не далась.
_PLAIN_KEEP = ("eyebrow", "heading", "text", "list")


def plain_slide(slide):
    """Слайд без раскладки: те же слова автора простым потоком (CC-33).

    Последняя ступень, а не запасной вариант «на всякий случай»: сюда попадает только
    то, что не взяли ни перебор раскладок, ни ремонт, ни две пересборки модели. Задача
    здесь одна — не потерять текст сотрудника и не выдать брак молча.

    Блоки, требующие раскладки, разворачиваются в текст: таблица — строками «ячейка —
    ячейка», полосы и расход — «подпись — величина». Слова автора остаются на слайде,
    и сверка дословности продолжает их видеть.
    """
    kept = []
    for block in slide.get("blocks", []):
        kind = block.get("type")
        if kind in _PLAIN_KEEP:
            kept.append({k: v for k, v in block.items() if k not in ("slot", "col", "span")})
        elif kind == "table":
            rows = [" — ".join(row.get("cells", [])) for row in block.get("rows", [])]
            if block.get("head"):
                rows.insert(0, " — ".join(block["head"]))
            kept.append({"type": "text", "content": rows})
        elif kind in ("bars", "kpi_row", "fields"):
            pairs = [f'{it.get("label", "")} — {it.get("value") or it.get("text", "")}'
                     for it in block.get("items", [])]
            kept.append({"type": "text", "content": pairs})
        elif kind == "progress":
            line = f'{block.get("label", "")} — {block.get("value", "")} из {block.get("cap", "")}'
            kept.append({"type": "text", "content": [line] + ([block["note"]] if block.get("note") else [])})
        elif kind == "steps":
            kept.append({"type": "text",
                         "content": [it.get("text", "") for it in block.get("items", [])]})
        elif kind == "card":
            kept.append({"type": "text", "content": list(block.get("paras", []))})
        elif kind == "callout":
            kept.append({"type": "text",
                         "content": [x for x in (block.get("value"), block.get("caption")) if x]})
    plain = {"bg": slide.get("bg", "light"), "layout": "flow", "blocks": kept}
    # Источник переживает упрощение: атрибуция чужих данных не зависит от того, удалось
    # ли движку разложить слайд (CC-33). Первый же живой прогон показал, что без этой
    # строки подвал пропадал ровно там, где слайд и так пострадал.
    if slide.get("source"):
        plain["source"] = slide["source"]
    return plain


def finish_deck(spec, mode, out_pptx, photos_dir, usage,
                per_slide_attempts=PER_SLIDE_ATTEMPTS, debug_dir=None):
    """Спека -> сборка в браузере -> пересборка непоместившихся слайдов -> .pptx.

    Общий хвост build_deck и `/render`. Раунд выглядит так: колода проходит подготовку
    (числа -> форма -> архетипы), собирается HTML-путём с перебором раскладок, и движок
    докладывает, какие слайды не легли. Непоместившиеся уходят на пересборку к модели В
    ИЗОЛЯЦИИ, вклеиваются на своё место — и следующий раунд начинается с подготовки, то
    есть вернувшийся слайд проходит форму НАРАВНЕ с остальными (CC-27 Ф0: раньше он её
    миновал, приезжал без ступеней кегля и ронял всю сборку KeyError'ом после оплаченного
    планирования).

    Бесплатное идёт первым (CC-13 Ф0) и в два хода: перебор раскладок внутри сборки —
    измеренный браузером — и детерминированный ремонт, который умеет то, чего перебор не
    умеет: разбить перегруженный слайд надвое. До модели доходит лишь то, что не взяли оба.

    Кидает DeckBuildError, если слайд не лёг за `per_slide_attempts` раундов пересборки.
    """
    spec = drop_engine_marks(spec)   # спека могла прийти после прошлой сборки
    validate_spec(spec)              # схема входа — один раз, до всякой сборки
    slides = list(spec["slides"])
    # Две РАЗНЫЕ метрики (CC-13 Ф0). «Чистота» — сколько слайдов легло без денег; это
    # качество МОДЕЛИ и перебора. «Пересобрано» — что стоило денег. Складывать их в одно
    # число нельзя: тогда платные пересборки прячутся за общим успехом.
    stats = {"slides_clean": 0, "slides_repaired": 0, "slides_recomposed": 0,
             "repair_calls": 0, "recompose_calls": 0, "rounds": 0}
    simplified = []          # слайды, отданные упрощённо: номер и претензия движка

    report = None
    for attempt in range(per_slide_attempts + 1):
        # Схему здесь НЕ перепроверяем: со второго раунда в слайдах живут служебные поля
        # самого движка (`_notch` и подобные), и схема входа о них знать не обязана.
        prepared = prepare_spec({"slides": slides}, photos_dir, debug_dir)
        slides = list(prepared["slides"])
        stats["rounds"] = attempt + 1
        report = render_deck(prepared, out_pptx, photos_dir=photos_dir, prepare=False)
        # Слайды после перебора — это то, что реально поехало в .pptx: дальше работаем
        # с ними, иначе следующий раунд пересобирал бы уже не ту раскладку.
        slides = list(report["spec"]["slides"])
        issues = report.get("issues") or {}
        if not issues:
            break
        if attempt == per_slide_attempts:
            # ПОСЛЕДНЕЕ СЛОВО — не отказ, а упрощение (CC-33). Раньше один неразложенный
            # слайд ронял всю колоду: на живых прогонах аналитики так сгорала работа за
            # 25 и 63 рубля, уже оплаченная. Теперь слайд, который не взяли ни перебор,
            # ни ремонт, ни модель, собирается по-простому: те же слова автора потоком,
            # без раскладки, которую движок не осилил. Брак при этом НЕ выдаётся молча —
            # он назван в отчёте сборки и доезжает до сотрудника отдельной строкой.
            for number in sorted(issues, reverse=True):
                slides[number - 1] = plain_slide(slides[number - 1])
                simplified.append({"slide": number, "why": "; ".join(issues[number])})
            prepared = prepare_spec({"slides": slides}, photos_dir, debug_dir)
            slides = list(prepared["slides"])
            report = render_deck(prepared, out_pptx, photos_dir=photos_dir, prepare=False)
            slides = list(report["spec"]["slides"])
            break
        # Правим с конца: вклейка может дать два слайда вместо одного, и номера ниже по
        # колоде сдвинутся — идя сверху вниз, мы бы правили уже не те позиции.
        for number in sorted(issues, reverse=True):
            claim = "; ".join(issues[number])
            # СНАЧАЛА БЕСПЛАТНО (CC-13 Ф0). Перебор раскладок уже отработал внутри сборки,
            # но у ремонта есть ход, которого у перебора нет: РАЗБИТЬ перегруженный слайд
            # надвое. Пока он справляется, модель не зовём.
            try:
                stats["repair_calls"] += 1
                fixed = repair_slide(slides[number - 1], number, len(slides), photos_dir)
            except RepairFailed:
                pass                       # не справился — это случай модели
            else:
                stats["slides_repaired"] += 1
                slides[number - 1:number] = fixed
                continue
            stats["recompose_calls"] += 1
            stats["slides_recomposed"] += 1
            new_slides = recompose_slide(
                slides[number - 1], claim, _deck_context(slides),
                number, len(slides), mode=mode, usage_out=usage,
            )
            slides[number - 1:number] = new_slides

    total = len(slides)
    stats["slides_total"] = total
    touched = stats["slides_recomposed"] + stats["slides_repaired"]
    stats["slides_clean"] = max(0, total - touched)
    stats["composer_clean_rate"] = stats["slides_clean"] / total if total else 0.0
    # Деньги: сколько слайдов обошлись без модели (чистые + починенные движком).
    stats["free_rate"] = ((total - stats["slides_recomposed"]) / total) if total else 0.0
    _dump(debug_dir, "final_spec.json", {"slides": slides})
    _dump(debug_dir, "build_stats.json", stats)

    stats["slides_simplified"] = len(simplified)
    warnings = deck_warnings({"slides": slides})
    for item in simplified:
        warnings.append(
            f"Слайд {item['slide']} собран упрощённо — текст на месте, раскладку движок "
            f"не подобрал ({item['why']})."
        )

    return {
        "slides": total,
        "missing_photos": report.get("missing_photos", []),
        "simplified": simplified,
        "warnings": warnings,
        "advice": report.get("advice", {}),
        "build_stats": stats,
    }


def build_deck(cleaned, photo_names, mode, out_pptx, photos_dir, usage,
               per_slide_attempts=PER_SLIDE_ATTEMPTS, debug_dir=None):
    """Полный compose -> послайдовая проверка/пересборка -> финальный рендер.

    Возвращает {slides, missing_photos, warnings}. Кидает DeckBuildError, если слайд не
    удалось разложить (с указанием слайда и причины). usage копится по всем вызовам Polza.
    `debug_dir` (опц.) — дампы plan/base_spec/final_spec для разбора без платного повтора.
    """
    spec = compose_spec(cleaned, photo_names, mode, usage, debug_dir=debug_dir,
                        photos_dir=photos_dir)
    return finish_deck(spec, mode, out_pptx, photos_dir, usage,
                       per_slide_attempts=per_slide_attempts, debug_dir=debug_dir)
