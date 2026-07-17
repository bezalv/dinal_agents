#!/usr/bin/env python3
"""
Структуризатор · часть 1 — ИЗВЛЕЧЕНИЕ (без LLM).

Источник (.txt / .docx) -> плоский текст с сохранением структуры:
- .txt — как есть (utf-8, фолбэк cp1251);
- .docx — python-docx; КРИТИЧНО сохраняем:
    * жирное начертание -> текстовый маркер **жирное**;
    * пустые абзацы (разделители смысловых блоков) -> пустые строки;
    * нумерацию «Слайд N» / «Шаг N» и любой текст — дословно, ничего не теряя.
Слова НЕ меняем — только переносим разметку в текстовый вид.
"""
import sys
from docx import Document
from docx.oxml.ns import qn


def _runs_to_text(paragraph):
    """Собрать текст абзаца, обернув жирные участки в **…**.
    Соседние run'ы одного начертания склеиваем, чтобы не плодить **a****b**."""
    out = []
    buf, buf_bold = "", False

    def flush():
        nonlocal buf
        if buf == "":
            return
        # маркером оборачиваем только если в куске есть непробельные символы
        if buf_bold and buf.strip():
            # перенести крайние пробелы наружу маркера: " **x** "
            lead = buf[:len(buf) - len(buf.lstrip())]
            trail = buf[len(buf.rstrip()):]
            out.append(f"{lead}**{buf.strip()}**{trail}")
        else:
            out.append(buf)
        buf = ""

    for run in paragraph.runs:
        is_bold = bool(run.bold)
        if is_bold != buf_bold:
            flush()
            buf_bold = is_bold
        buf += run.text
    flush()
    return "".join(out)


def _iter_block_items(document):
    """Идём по телу документа в исходном порядке: абзацы и таблицы.
    (python-docx по умолчанию не отдаёт их вперемешку.)"""
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    body = document.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield Table(child, document)


def _extract_docx(path):
    doc = Document(path)
    lines = []
    for block in _iter_block_items(doc):
        if block.__class__.__name__ == "Paragraph":
            lines.append(_runs_to_text(block))      # пустой абзац -> пустая строка
        else:  # Table — строки через таб, ячейки могут быть многострочными
            for row in block.rows:
                cells = [c.text.replace("\n", " ").strip() for c in row.cells]
                lines.append("\t".join(cells))
    return "\n".join(lines)


def _extract_txt(path):
    for enc in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            with open(path, encoding=enc) as f:
                return f.read()
        except UnicodeDecodeError:
            continue
    with open(path, encoding="utf-8", errors="replace") as f:  # последний шанс
        return f.read()


def extract_text(path):
    """Главная точка входа: путь к файлу -> плоский текст с разметкой."""
    low = path.lower()
    if low.endswith(".docx"):
        return _extract_docx(path)
    if low.endswith(".txt"):
        return _extract_txt(path)
    raise ValueError(f"Неподдерживаемый формат: {path} (нужен .txt или .docx)")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(extract_text(sys.argv[1]))
