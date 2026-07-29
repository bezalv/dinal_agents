#!/usr/bin/env python3
"""
ДИНАЛ · vision-критик колоды (CC-13 Ф1).

Смотрит на ОТРЕНДЕРЕННЫЕ слайды, а не на спеку. Это принципиально: по спеке судит код,
и он это уже делает (`Canvas.check`, `deck_warnings`, `layout_issues`). Ценность критика
ровно в том, что он видит то же, что человек, открывший файл: мелкий скриншот, пустую
колонку, ряд одинаковых чисел, в котором не за что зацепиться. Ни одна из существующих
проверок этого не находит — все три отставания на сверке 6-на-6 нашёл человек глазами.

Выход — ADVISORY: замечания едут в отчёт сборки рядом с `deck_warnings`. Автоматической
пересборки по ним нет: это цикл «критик -> пересборка», он дорогой и мерить его нужно
отдельно.

РЕЖИМ ПОДАЧИ РЕШАЕТ БОЛЬШЕ, ЧЕМ ПРОМПТ (замер CC-13 Ф1б, знание неочевидное).

Поштучный режим держали ради точности нумерации — опасение не подтвердилось ни разу:
в пачках по 6 и по 9 модель ни разу не сбилась с номерами. Зато поштучно он оказался
и дороже (0.783 против 0.530 руб на колоду), и ВДВОЕ СЛЕПЕЕ: из шести настоящих
`media/major` он оставил три, а обе пачки — все шесть.

Причина в том, ЧТО модель может сравнить. В пачке слайды лежат рядом, и зажатый в
боковую зону скриншот выделяется на фоне соседей. Поштучно каждый слайд судится
изолированно, и после эталона «здесь всё нормально» модель склонна молчать — тот же
позитивный образец, который в пачке даёт якорь, поштучно глушит находки.

Отсюда рабочий режим — ПАЧКА (6). Эталон подаётся один раз на пачку, поэтому он ещё
и окупается: цена вчетверо ниже, чем у некалиброванного поштучного прогона.
"""
import base64
import io
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import get_api_key, get_base_url  # noqa: E402

DEFAULT_CRITIC_MODEL = "google/gemini-2.5-flash"
# Без явной базы клиент уходит в OpenAI и получает 401 на ключе Polza — первый прогон
# гейта Ф1 сгорел ровно на этом.
DEFAULT_BASE_URL = "https://polza.ai/api/v1"
_PROMPT_PATH = Path(__file__).resolve().parent.parent / "critic_system_prompt.md"

# Классы дефектов, которые критик вправе вернуть. Чужой класс — сигнал, что модель
# сочиняет свою таксономию; такие замечания отбрасываем, чтобы отчёт оставался читаемым.
CLASSES = ("media", "empty", "crowding", "hierarchy", "truncation", "balance")
SEVERITIES = ("major", "minor")

SOFFICE = os.environ.get("SOFFICE_BIN") or r"C:\Program Files\LibreOffice\program\soffice.exe"


# Картинка в запросе — это сотни килобайт: ответ приходит заметно дольше текстового.
# Без явного таймаута и повтора прогон на живой сети рвётся посреди колоды, и критик
# «молчит» не потому, что дефектов нет, а потому что до модели не дошёл.
REQUEST_TIMEOUT = 90.0
ATTEMPTS = 2


def _client():
    from openai import OpenAI
    return OpenAI(api_key=get_api_key(), base_url=get_base_url() or DEFAULT_BASE_URL,
                  timeout=REQUEST_TIMEOUT, max_retries=ATTEMPTS)


# ЭТАЛОН (CC-13 Ф1б). Дизайн-код словами не описать: первый прогон дал 30 придирок из 37
# в духе «слева контент, справа пусто» — критик судил по универсальному представлению о
# хорошей презентации («заполни пространство»), а у нас воздух и асимметрия это приём.
# Отсюда же нестабильность: на трёх слайдах с цифрой-подложкой он молчал, на четвёртом
# придирался — поведение без якоря.
#
# Якорь даётся образцом, а не новым правилом: вот эталонные слайды, на них замечаний нет.
# Пустая правая часть перестаёт быть дефектом, потому что на образце она такая же.
_REFERENCE_REPLY = '{"issues": []}'

def _reference_messages(reference_paths):
    """Пары «эталонный слайд -> замечаний нет» перед проверяемым слайдом.

    Эталон ОДНОСТОРОННИЙ и это сознательно: негативный образец нужен был бы поштучному
    режиму, где калибровка приглушала половину настоящих находок, но мы выбрали пачку —
    в ней приглушения нет. Улучшать прибор дальше вместо того, чтобы им пользоваться,
    смысла нет.
    """
    msgs = []
    for p in reference_paths or []:
        uri = _data_uri(p)
        if uri is None:
            continue
        msgs.append({"role": "user", "content": [
            {"type": "text", "text": "Слайд презентации. Что не так визуально? Только JSON."},
            {"type": "image_url", "image_url": {"url": uri}},
        ]})
        msgs.append({"role": "assistant", "content": _REFERENCE_REPLY})
    return msgs


def _prompt():
    return _PROMPT_PATH.read_text(encoding="utf-8")


def render_slides(pptx_path, out_dir, dpi=84):
    """pptx -> PDF -> PNG постранично. Возвращает список путей в порядке слайдов.

    dpi 84 (~1120x630) — сознательный минимум: композицию, размер скриншота и вес чисел
    на нём видно, а вес запроса вдвое меньше, чем на 110 dpi. С крупными картинками
    ответы начинали рваться по таймауту, и критик «молчал» не потому, что дефектов нет.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run([SOFFICE, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir),
                    str(pptx_path)], check=True, capture_output=True, timeout=600)
    pdf_path = out_dir / (Path(pptx_path).stem + ".pdf")

    import fitz
    doc = fitz.open(str(pdf_path))
    paths = []
    for i, page in enumerate(doc, 1):
        p = out_dir / ("slide-%02d.png" % i)
        page.get_pixmap(dpi=dpi).save(str(p))
        paths.append(str(p))
    return paths


def _data_uri(path):
    """Картинка -> data-uri. Файла нет — None: критик advisory, он не роняет сборку
    из-за того, что рендер не отдал страницу."""
    p = Path(path)
    if not p.is_file():
        return None
    return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii")


def _accumulate(acc, resp):
    try:
        u = (resp.model_dump() or {}).get("usage") or {}
    except Exception:  # noqa: BLE001
        u = {}
    acc["prompt_tokens"] = (acc.get("prompt_tokens") or 0) + (u.get("prompt_tokens") or 0)
    acc["completion_tokens"] = (acc.get("completion_tokens") or 0) + (u.get("completion_tokens") or 0)
    cost = u.get("cost_rub", u.get("cost"))
    if cost is not None:
        acc["cost_rub"] = (acc.get("cost_rub") or 0.0) + float(cost)


def _extract_json(content):
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        text = text[4:] if text.startswith("json") else text
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("в ответе нет JSON")
    return json.loads(text[start:end + 1])


def _clean(issues, slide_no):
    """Оставить только замечания заявленного вида. Мусор молча выбрасываем: критик —
    advisory-инструмент, он не вправе уронить сборку своей фантазией."""
    out = []
    for it in issues or []:
        if not isinstance(it, dict):
            continue
        cls = str(it.get("class", "")).strip().lower()
        sev = str(it.get("severity", "")).strip().lower()
        what = str(it.get("what", "")).strip()
        if cls not in CLASSES or sev not in SEVERITIES or len(what) < 12:
            continue
        out.append({"slide": slide_no, "class": cls, "severity": sev, "what": what})
    return out


def review_slide(png_path, slide_no, model=None, usage_out=None, mode="live", verbose=False,
                 reference_paths=None):
    """Один слайд -> список замечаний. Никогда не кидает: критик не должен ронять сборку."""
    if mode == "fake":
        return []
    uri = _data_uri(png_path)
    if uri is None:
        return []
    client = _client()
    model = model or os.environ.get("POLZA_CRITIC_MODEL") or DEFAULT_CRITIC_MODEL
    messages = [{"role": "system", "content": _prompt()}]
    messages.extend(_reference_messages(reference_paths))
    messages.append({"role": "user", "content": [
        {"type": "text", "text": "Слайд презентации. Что не так визуально? Только JSON."},
        {"type": "image_url", "image_url": {"url": uri}},
    ]})
    try:
        resp = client.chat.completions.create(model=model, messages=messages, temperature=0)
        if usage_out is not None:
            _accumulate(usage_out, resp)
        data = _extract_json(resp.choices[0].message.content)
        return _clean(data.get("issues"), slide_no)
    except Exception as exc:  # noqa: BLE001 — критик advisory, его отказ не ломает сборку
        if verbose:
            print("[critic] слайд %d: %s" % (slide_no, exc))
        return []


def review_batch(png_paths, model=None, usage_out=None, mode="live", verbose=False,
                 reference_paths=None, first_no=1):
    """Вся колода одним вызовом. Дешевле, но модель обязана сама проставить номера —
    именно здесь она их и путает, что видно в замере."""
    if mode == "fake":
        return []
    client = _client()
    model = model or os.environ.get("POLZA_CRITIC_MODEL") or DEFAULT_CRITIC_MODEL
    content = [{"type": "text", "text":
                "Слайды презентации по порядку, начиная с номера %d. Для КАЖДОГО слайда "
                "укажи его номер и замечания. Верни JSON вида "
                '{"slides": [{"slide": %d, "issues": [...]}, ...]}. Только JSON.'
                % (first_no, first_no)}]
    for p in png_paths:
        uri = _data_uri(p)
        if uri is not None:
            content.append({"type": "image_url", "image_url": {"url": uri}})
    messages = [{"role": "system", "content": _prompt()}]
    messages.extend(_reference_messages(reference_paths))
    messages.append({"role": "user", "content": content})
    try:
        resp = client.chat.completions.create(model=model, messages=messages, temperature=0)
        if usage_out is not None:
            _accumulate(usage_out, resp)
        data = _extract_json(resp.choices[0].message.content)
        out = []
        for entry in data.get("slides") or []:
            try:
                no = int(entry.get("slide"))
            except (TypeError, ValueError):
                continue
            out.extend(_clean(entry.get("issues"), no))
        return out
    except Exception as exc:  # noqa: BLE001
        if verbose:
            print("[critic] пачка: %s" % exc)
        return []


def review_deck(pptx_path, work_dir, model=None, usage_out=None, mode="live",
                batch_size=1, verbose=False, reference_paths=None):
    """Собранная колода -> список замечаний [{slide, class, severity, what}].

    `batch_size` — сколько слайдов в одном запросе. 1 — по слайду (номер перепутаться не
    может). Больше — дешевле за счёт того, что эталон и системный промпт подаются один раз
    на пачку, но нумерацию проставляет модель. Размер выбирается ЗАМЕРОМ.
    """
    pngs = render_slides(pptx_path, work_dir)
    if batch_size <= 1:
        issues = []
        for i, p in enumerate(pngs, 1):
            issues.extend(review_slide(p, i, model=model, usage_out=usage_out, mode=mode,
                                       verbose=verbose, reference_paths=reference_paths))
        return issues
    issues = []
    for start in range(0, len(pngs), batch_size):
        chunk = pngs[start:start + batch_size]
        issues.extend(review_batch(chunk, model=model, usage_out=usage_out, mode=mode,
                                   verbose=verbose, reference_paths=reference_paths,
                                   first_no=start + 1))
    return issues


# Классы, которые ОПИСЫВАЮТ СЛЕДСТВИЕ мелкого медиа, а не самостоятельный дефект.
# «Слева перегружено, справа мелкий скриншот и пустота» — это переформулировка
# «скриншот мелкий», а не второе замечание.
_DERIVED_OF_MEDIA = ("balance", "empty")


def dedupe_issues(issues):
    """Схлопнуть замечания, описывающие ОДИН физический дефект в разных классах.

    Считать такие дубли отдельными замечаниями значит завышать шум критика: на слайдах
    с зажатым скриншотом один дефект давал по два-три пункта, и доля «придирок» росла
    на ровном месте. Правило узкое: убираем только производные классы и только на тех
    слайдах, где уже назван `media` — самостоятельная пустота на слайде без картинки
    остаётся замечанием.
    """
    by_slide = {}
    for it in issues:
        by_slide.setdefault(it["slide"], []).append(it)

    out = []
    for slide in sorted(by_slide):
        group = by_slide[slide]
        has_media = any(g["class"] == "media" for g in group)
        seen = set()
        for it in sorted(group, key=lambda x: (x["severity"] != "major", x["class"])):
            if has_media and it["class"] in _DERIVED_OF_MEDIA:
                continue
            if it["class"] in seen:      # один класс — одно замечание на слайд
                continue
            seen.add(it["class"])
            out.append(it)
    return out


def format_issues(issues):
    """Замечания -> строки для отчёта сборки (рядом с deck_warnings)."""
    return ["Слайд %d [%s/%s]: %s" % (i["slide"], i["class"], i["severity"], i["what"])
            for i in sorted(issues, key=lambda x: (x["slide"], x["severity"]))]
