#!/usr/bin/env python3
"""
Страж дословности — «слова автора не теряются».

CC-04, новый контракт блоков. Раньше (структуризатор) текст автора лежал в плоских
полях макета — сверка была почти по строке. Теперь он размазан по блокам РАЗНЫХ типов
(heading, text, number, list, steps, card), и страж обязан обойти дерево слайд→блоки,
собрать ТОЛЬКО контент-несущие поля, нормализовать и сверить с исходником.

Что НЕ идёт в сверку (это не слова автора, а режиссура/навигация):
  - `eyebrow.text` — кикеры/метки разделов (композитору разрешено их сочинять);
  - `steps[].num` — нумерация шагов (служебная);
  - структурные поля (`type`, `role`, `col`, `span`, `gap`, `color`, `bg`, `anchor`,
    `mode`, `focus`, `region`, `source`, `height`, `bleed`, `width`).

Сверяем словоформы букв (Unicode-слова длиной ≥2), а НЕ цифры/односимвольные предлоги:
цифры и нумерация визуальны, их совпадение не гарантируется и не важно для «слов автора».
"""
import re
from collections import Counter

# Тип блока -> как достать из него ДОСЛОВНЫЙ текст автора. Блоки без записи здесь
# (eyebrow, rule, image) в сверку не вносят ничего.
_CONTENT_EXTRACTORS = {
    "heading": lambda b: [b.get("text", "")],
    "number": lambda b: [b.get("text", "")],
    "text": lambda b: _as_list(b.get("content", "")),
    "list": lambda b: list(b.get("items", [])),
    "steps": lambda b: [it.get("text", "") for it in b.get("items", [])],  # num — служебный
    "card": lambda b: list(b.get("paras", [])),
    # fields: и метка (авторское название поля — «Цель шага», «Проверка»), и текст —
    # слова автора, лишь визуально приглушённые. Обе части идут в сверку дословности.
    "fields": lambda b: [x for it in b.get("items", []) for x in (it.get("label", ""), it.get("text", ""))],
    # kpi_row (CC-10): значение (числа вне сверки by design) и подпись — слова автора.
    "kpi_row": lambda b: [x for it in b.get("items", []) for x in (it.get("value", ""), it.get("label", ""))],
    # cta (CC-12): надпись на кнопке — тоже слова автора. Выглядит «интерфейсно», но это
    # обещание клиенту: сочинить её за автора нельзя. hairline текста не несёт вовсе.
    "cta": lambda b: [b.get("text", "")],
    # bars (CC-30): подпись строки и величина — авторские. Величина выглядит «данными»,
    # но взята она из текста сотрудника, и сочинить её за него нельзя; долю полосы движок
    # считает из неё же, поэтому подмена числа была бы ещё и подменой картинки.
    "bars": lambda b: [x for it in b.get("items", []) for x in (it.get("label", ""), it.get("value", ""))],
    # progress (CC-30): подпись, оба числа и пояснение — слова и величины автора.
    # Долю движок считает из них же, поэтому подмена числа была бы подменой полосы.
    "progress": lambda b: [b.get("label", ""), b.get("value", ""), b.get("cap", ""),
                           b.get("note", "")],
    # table (CC-30): каждая ячейка — слова или величина автора, включая заголовки колонок
    # («Наименование», «Стоимость, руб» — это его формулировки, а не наше оформление).
    "table": lambda b: list(b.get("head") or []) + [c for row in b.get("rows", [])
                                                    for c in row.get("cells", [])],
    # callout (CC-18): и число, и подпись под ним — слова автора. Число выглядит
    # «данными», но взято оно из авторского текста, и сочинить его за автора нельзя.
    "callout": lambda b: [b.get("value", ""), b.get("caption", "")],
}


def _as_list(content):
    return list(content) if isinstance(content, (list, tuple)) else [content]


def _tokens(s):
    """Слова автора: буквенные токены длиной ≥2, регистр не важен. Цифры/одиночные буквы
    (нумерация, предлоги «и/в/с») — вне сверки: они визуальны и вездесущи."""
    return re.findall(r"[^\W\d_]{2,}", (s or "").replace("**", "").lower(), re.UNICODE)


def collect_author_text(spec):
    """Собрать весь контент-несущий текст спеки в одну строку (обход слайд→блоки)."""
    out = []
    for slide in spec.get("slides", []):
        # Источник данных — слова автора наравне с абзацем (CC-33). Он живёт полем слайда,
        # а не блоком, но для сверки это тот же текст: атрибуцию чужих данных терять нельзя.
        if slide.get("source"):
            out.append(slide["source"])
        for block in slide.get("blocks", []):
            extractor = _CONTENT_EXTRACTORS.get(block.get("type"))
            if extractor:
                out.extend(x for x in extractor(block) if x)
    return " ".join(out)


def verbatim_diff(author_text, spec):
    """Вернуть (missing, fabricated).

    missing — Counter слов автора, которых НЕТ в контенте спеки (потеряны/перефразированы).
    fabricated — set слов, появившихся в контенте спеки, которых у автора не было.
    Идеал — оба пустые. Метки (eyebrow) и нумерация в fabricated не попадают (не собираются).
    """
    author = Counter(_tokens(author_text))
    composed = Counter(_tokens(collect_author_text(spec)))
    missing = author - composed
    fabricated = set(composed) - set(author)
    return missing, fabricated
