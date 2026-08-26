#!/usr/bin/env python3
"""
Раскладка скринов по слайдам: производные данные для предпросмотра (CC-06 Фаза 3).

РАЗМЕЩАЕТ композитор (LLM ставит `shot`-блоки в спеку по смыслу). Здесь — детерминированная
СВОДКА для предпросмотра: где какой скрин стоит, насколько совпал с тезисом слайда и почему.
matchConfidence считаем кодом (пересечение чисел/темы разбора с текстом слайда), а не просим
модель оценить саму себя — оценка честная, бесплатная и тестируемая.

Выход зеркалит contracts/layoutPlacementSchema:
  placements: [{slide, thesis, imageId, matchConfidence, reason}]
  unplaced:   [{imageId, filename, reason}]
`imageId` здесь = имя файла (deck-сервис оперирует файлами; backend мапит имена на
attachment id — у него есть соответствие).
"""
import re

# Совпадение ЧИСЕЛ — сильный сигнал (дашборд доказывает сумму на слайде).
_CONF_NUMBER_MATCH = 0.9
# Только тематическое пересечение слов — средний сигнал.
_CONF_TOPIC_BASE = 0.35
_CONF_TOPIC_PER_WORD = 0.1
_CONF_TOPIC_CAP = 0.7
# Ничего не совпало — «лучшая догадка» композитора, честно низкая.
_CONF_GUESS = 0.2

# Слова короче — предлоги/союзы, шумят.
_MIN_WORD = 4


def _digit_runs(s):
    """Прогоны цифр ≥3 (суммы, счётчики) — пробелы/шпации внутри числа игнорируем."""
    cleaned = re.sub(r"[\s  ]", "", s or "")
    return {run for run in re.findall(r"\d{3,}", cleaned)}


def _words(s):
    return {w for w in re.findall(r"[^\W\d_]+", (s or "").lower()) if len(w) >= _MIN_WORD}


def _slide_text(slide):
    """Весь текст слайда (включая eyebrow — тезис часто в кикере). Подписи shot не берём:
    их сочинил композитор из разбора — совпадение с самим собой не доказательство."""
    parts = []
    for b in slide.get("blocks", []):
        t = b.get("type")
        if t in ("eyebrow", "heading", "number"):
            parts.append(b.get("text", ""))
        elif t == "text":
            content = b.get("content", "")
            parts.extend(content if isinstance(content, list) else [content])
        elif t == "list":
            parts.extend(b.get("items", []))
        elif t == "steps":
            parts.extend(it.get("text", "") for it in b.get("items", []))
        elif t == "card":
            parts.extend(b.get("paras", []))
        elif t == "fields":
            parts.extend(x for it in b.get("items", []) for x in (it.get("label", ""), it.get("text", "")))
        elif t == "progress":
            parts.extend([b.get("label", ""), b.get("value", ""), b.get("cap", ""),
                          b.get("note", "")])
        elif t == "table":
            parts.extend(b.get("head") or [])
            parts.extend(c for row in b.get("rows", []) for c in row.get("cells", []))
        elif t == "bars":
            parts.extend(x for it in b.get("items", []) for x in (it.get("label", ""), it.get("value", "")))
        elif t == "kpi_row":
            parts.extend(x for it in b.get("items", []) for x in (it.get("value", ""), it.get("label", "")))
        elif t == "callout":
            # Число и подпись — авторские, они и есть тема слайда для сопоставления
            # со скриншотом. Сам источник картинки, как и у shot, доказательством не служит.
            parts.extend([b.get("value", ""), b.get("caption", "")])
        elif t == "cta":
            parts.append(b.get("text", ""))
    return " ".join(parts)


def _thesis(slide):
    """Тезис слайда для предпросмотра: первый heading/number, иначе eyebrow, иначе начало текста."""
    for want in ("heading", "number"):
        for b in slide.get("blocks", []):
            if b.get("type") == want and b.get("text"):
                return b["text"]
    for b in slide.get("blocks", []):
        if b.get("type") == "eyebrow" and b.get("text"):
            return b["text"]
    text = _slide_text(slide)
    return text[:80] if text else "(без текста)"


def score_match(analysis, slide_text):
    """(confidence, reason) — насколько разбор картинки совпал с текстом слайда."""
    if not analysis or analysis.get("kind") == "unrecognized":
        return 0.0, "файл не распознан"

    slide_nums = _digit_runs(slide_text)
    image_nums = set()
    for n in analysis.get("numbers", []):
        image_nums |= _digit_runs(n)
    matched_nums = sorted(slide_nums & image_nums)
    if matched_nums:
        shown = ", ".join(matched_nums[:3])
        return _CONF_NUMBER_MATCH, f"совпали числа: {shown}"

    overlap = sorted(_words(analysis.get("topic", "")) & _words(slide_text))
    if overlap:
        conf = min(_CONF_TOPIC_CAP, _CONF_TOPIC_BASE + _CONF_TOPIC_PER_WORD * len(overlap))
        return conf, "тема пересекается: " + ", ".join(overlap[:4])

    return _CONF_GUESS, "лучшая догадка композитора — прямых совпадений темы/чисел нет"


# Блоки, которыми композитор ставит картинку на слайд. `shot` — скриншот-улика в рамке
# с подписью, `image` — фотография или рендер в зоне раскладки. Для сводки это одно и то
# же событие: картинка НАШЛА своё место. Раньше здесь стоял только `shot`, и на живом КП
# (CC-26) все три фотографии объекта — размещённые композитором на слайдах 1, 2 и 11 —
# показывались сотруднику как «не размещены». Сводка, называющая размещённое потерянным,
# хуже отсутствия сводки.
_PLACING_BLOCKS = ("shot", "image")


def build_placements(spec, analyses):
    """Спека с картинками + разборы картинок -> (placements, unplaced).

    Одна картинка на один слайд — соблюдает композитор; если он поставил один скрин
    дважды, в placements попадут оба (предпросмотр покажет, сотрудник переставит).
    """
    placements = []
    placed = set()
    for i, slide in enumerate(spec.get("slides", []), 1):
        text = _slide_text(slide)
        for b in slide.get("blocks", []):
            if b.get("type") not in _PLACING_BLOCKS:
                continue
            name = b.get("source", "")
            conf, reason = score_match(analyses.get(name), text)
            placements.append({
                "slide": i,
                "thesis": _thesis(slide),
                "imageId": name,
                "matchConfidence": round(conf, 2),
                "reason": reason,
            })
            placed.add(name)

    unplaced = []
    for name, analysis in analyses.items():
        if name in placed:
            continue
        if not analysis or analysis.get("kind") == "unrecognized":
            reason = "файл не распознан"
        else:
            reason = ("не понял, куда поставить: «" + analysis.get("topic", "")[:60]
                      + "» — укажите слайд")
        unplaced.append({"imageId": name, "filename": name, "reason": reason})
    return placements, unplaced
