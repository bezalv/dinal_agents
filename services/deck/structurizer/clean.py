#!/usr/bin/env python3
"""
Структуризатор · часть 2 — ЧИСТКА (без LLM).

Убираем ОЧЕВИДНЫЙ не-словесный мусор. СЛОВА НЕ МЕНЯЕМ — только шум:
- висячие переносы: «сло-\nво» -> «слово» (склейка разорванных строк);
- колонтитулы и маркеры страниц: «стр. 3 из 7», «Страница 3», «3 / 7», «- 4 -»;
- повторяющиеся короткие строки-колонтитулы (≥3 раз) -> удалить;
- двойные пробелы/табы внутри строки -> один пробел;
- 3+ пустых строк подряд -> максимум одна пустая (разделитель блоков сохраняем);
- дефис-как-тире « - » -> « — » (по явному требованию; слов не трогает).
"""
import re
import sys

# Маркеры страниц / колонтитулов — удаляем строку целиком, если ВСЯ строка такая.
_PAGE_PATTERNS = [
    re.compile(r"^стр\.?\s*\d+\s*(?:из|/)\s*\d+$", re.IGNORECASE),
    re.compile(r"^страница\s+\d+(?:\s*(?:из|/)\s*\d+)?$", re.IGNORECASE),
    re.compile(r"^page\s+\d+(?:\s*(?:of|/)\s*\d+)?$", re.IGNORECASE),
    re.compile(r"^\d{1,4}\s*/\s*\d{1,4}$"),          # «3 / 7»
    re.compile(r"^[-–—]\s*\d{1,4}\s*[-–—]$"),         # «- 4 -»
]

# Защищённые строки — никогда не считаем мусором (нумерация смысловых блоков).
_PROTECTED = re.compile(r"^\s*(?:слайд|шаг|этап|раздел)\s+\d+", re.IGNORECASE)


def _is_page_marker(line):
    s = line.strip()
    return any(p.match(s) for p in _PAGE_PATTERNS)


def clean(text):
    # 0) нормализуем переводы строк
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # 1) склейка висячих переносов: буква + «-» + перенос + буква -> слитно
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)

    lines = text.split("\n")

    # 2) выкинуть строки-маркеры страниц
    lines = [ln for ln in lines if not _is_page_marker(ln)]

    # 3) убрать повторяющиеся короткие колонтитулы (≥3 одинаковых коротких строк)
    counts = {}
    for ln in lines:
        s = ln.strip()
        if s:
            counts[s] = counts.get(s, 0) + 1
    runners = {
        s for s, c in counts.items()
        if c >= 3 and len(s) <= 80 and not _PROTECTED.match(s)
    }
    if runners:
        lines = [ln for ln in lines if ln.strip() not in runners]

    # 4) внутри строки: табы/множественные пробелы -> один пробел; обрезать хвосты
    cleaned = []
    for ln in lines:
        ln = re.sub(r"[ \t ]+", " ", ln).strip()
        # 6) дефис-как-тире: « - » -> « — » (между пробелами; внутрисловный дефис цел)
        ln = re.sub(r" - ", " — ", ln)
        cleaned.append(ln)

    # 5) схлопнуть 3+ пустых строки до одной пустой
    out, blank = [], 0
    for ln in cleaned:
        if ln == "":
            blank += 1
            if blank <= 1:
                out.append(ln)
        else:
            blank = 0
            out.append(ln)
    # обрезать пустые строки по краям
    while out and out[0] == "":
        out.pop(0)
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from extract import extract_text
    print(clean(extract_text(sys.argv[1])))
