#!/usr/bin/env python3

"""

Типографика чисел ДИНАЛ — детерминированно кодом, НЕ промптом (CC-07).



Модель ненадёжно расставляет разряды/шпации; делаем это в pipeline после compose.

Правила (решение Сани, план CC-07):

  - группировка целых **≥5 цифр** узкой неразрывной шпацией U+202F: `1132269` → `1 132 269`;

  - узкий неразрывный пробел перед `₽`/`руб`;

  - десятичная точка → русская запятая между цифрами: `×2.4` → `×2,4`, `2.5%` → `2,5%`.

Беречь (НЕ трогать):

  - годы 1900–2099 — они 4-значные, под порог группировки (≥5) не попадают by design;

  - номера шагов (`steps[].num` — служебное, в обход не входит);

  - телефоны/длинные коды — цельный прогон ≥10 цифр или с префиксом `+` не группируем;

  - диапазоны `1–5` — однозначные вокруг тире под порог не попадают.



Грабля verbatim: страж сверяет только БУКВЕННЫЕ слова (`[^\\W\\d_]{2,}`), цифры вне сверки —

поэтому нормализация числа НЕ меняет набор токенов и не может ложно сработать. Форматирование

выведено из-под стража самой его конструкцией (см. тест-инвариант в test_numfmt).



Обходим ТЕ ЖЕ контент-несущие поля, что и verbatim.collect_author_text (симметрия):

heading/number.text, text.content, list.items, steps[].text, card.paras, fields[].label+text.

eyebrow и steps[].num — навигация, их числа (метки разделов, нумерация) не форматируем.

"""

import copy

import re



# U+202F narrow no-break space — разрядная шпация и пробел перед ₽ (не рвётся, узкий).

THIN = " "

# Существующие пробелы перед ₽, которые нормализуем в узкий: обычный, NBSP, узкий.

_SPACES = "   "



# Порог группировки: целые от 5 цифр. 4-значное (годы, «1000») не трогаем.

_GROUP_MIN = 5

# Прогон ≥10 цифр — вероятно телефон/идентификатор, не денежная сумма: не группируем.

_PHONE_LEN = 10





def _group_run(run):

    """Разбить строку цифр на группы по 3 справа, склеить узкой шпацией."""

    n = len(run)

    parts = [run[max(0, i - 3):i] for i in range(n, 0, -3)]

    return THIN.join(reversed(parts))





def _bind_existing_groups(s):

    """Пробел МЕЖДУ группами цифр — узкая неразрывная шпация.



    Автор часто пишет сумму уже с разрядами: «12 992 031». Группировщик ниже такого числа

    не видит — он ищет СЛИТНЫЕ прогоны цифр, а здесь их три коротких. Обычный пробел между

    ними остаётся местом переноса, и в узкой колонке сумма разрывается пополам:

    «12 992» на одной строке, «031 ₽» на другой. Это уже не сумма, а две строки цифр.



    Слова автора не меняются: пробел остаётся пробелом, меняется только его вид —

    ровно то же, что делает привязка `₽` к числу.

    """

    def bind(match):
        cluster = match.group(0)
        # Телефон — не сумма: его набор мы не меняем. Признак — «+» перед числом или
        # дефис внутри кластера («+7 900 123-45-67»).
        if "+" in match.group(0) or "-" in cluster:
            return cluster
        start = match.start()
        if start > 0 and s[start - 1] == "+":
            return cluster
        return re.sub(r"(?<=\d)[" + _SPACES + r"](?=\d)", THIN, cluster)

    # Кластер — число, записанное группами: «12 992 031», «+7 900 123-45-67», «2 687».
    return re.sub(r"\d[\d" + _SPACES + r"\-]*\d", bind, s)





def _group_numbers(s):

    """Сгруппировать разряды у цельных прогонов цифр 5..9 длиной (не телефоны, не с `+`)."""

    def repl(m):

        run = m.group(0)

        prev = s[m.start() - 1] if m.start() > 0 else ""

        if len(run) < _GROUP_MIN or len(run) >= _PHONE_LEN or prev == "+":

            return run

        return _group_run(run)



    return re.sub(r"\d+", repl, s)





# Календарная запись: ДД.ММ.ГГ или ДД.ММ.ГГГГ. Три группы — намеренно: двухчастное
# «2.4» с равным успехом читается как дробь, и угадывать за автора мы не будем.
_DATE = re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(\d{2,4})(?!\d)")

# Максимальные день и месяц — отсекают «10.20.30», которое датой не является.
_MAX_DAY = 31
_MAX_MONTH = 12


def _is_date(match):
    day, month = int(match.group(1)), int(match.group(2))
    return 1 <= day <= _MAX_DAY and 1 <= month <= _MAX_MONTH


def _decimal_comma(s):

    """Десятичная точка между цифрами → запятая. Точку-конец предложения не трогаем.

    Календарные записи не трогаем тоже: «до 29.09.25г» — это дата, а не число, и запятые
    вместо точек превращают её в нечитаемое «29,09,25г». На живом КП (CC-26) это случилось
    ровно так — в кикере слайда дата уцелела, в заголовке испортилась, и на одном слайде
    оказалось два разных написания одной даты.
    """

    keep = [m.span() for m in _DATE.finditer(s) if _is_date(m)]

    out, last = [], 0

    for start, end in keep:
        out.append(re.sub(r"(?<=\d)\.(?=\d)", ",", s[last:start]))
        out.append(s[start:end])            # дата уходит в результат как есть
        last = end

    out.append(re.sub(r"(?<=\d)\.(?=\d)", ",", s[last:]))

    return "".join(out)





# Денежные единицы, которые НЕ должны отрываться ни от числа слева, ни от `₽` справа.

_UNITS = r"млн|млрд|трлн|тыс\.?"





def _bind_units(s):

    """Число + единица (млн/млрд/тыс) склеить узкой шпацией: `89,8 млн` -> `89,8 млн`."""

    return re.sub(r"(\d)[" + _SPACES + r"]+(" + _UNITS + r")", r"\1" + THIN + r"\2", s)





def _ruble_space(s):

    """Узкий неразрывный пробел перед `₽`/`руб`. Привязываем к предыдущему СЛОВУ-ИЛИ-ЧИСЛУ

    (не только к цифре): иначе `89,8 млн ₽` рвётся и знак валюты уезжает на новую строку."""

    return re.sub(r"([0-9A-Za-zА-Яа-яЁё])[" + _SPACES + r"]*(₽|руб\b\.?)", r"\1" + THIN + r"\2", s)





def format_number_text(s):

    """Применить типографику чисел к одной строке. Идемпотентно."""

    if not s:

        return s

    s = _decimal_comma(s)

    s = _bind_existing_groups(s)

    s = _group_numbers(s)

    s = _bind_units(s)

    s = _ruble_space(s)

    return s





def _fmt_block(block):

    """Отформатировать числа в контент-несущих полях блока (мутирует переданный блок)."""

    t = block.get("type")

    if t in ("heading", "number"):

        block["text"] = format_number_text(block.get("text", ""))

    elif t == "text":

        content = block.get("content")

        if isinstance(content, list):

            block["content"] = [format_number_text(x) for x in content]

        else:

            block["content"] = format_number_text(content or "")

    elif t == "list":

        block["items"] = [format_number_text(x) for x in block.get("items", [])]

    elif t == "steps":

        for item in block.get("items", []):

            item["text"] = format_number_text(item.get("text", ""))  # num — служебный, не трогаем

    elif t == "card":

        block["paras"] = [format_number_text(x) for x in block.get("paras", [])]

    elif t == "fields":

        for item in block.get("items", []):

            item["label"] = format_number_text(item.get("label", ""))

            item["text"] = format_number_text(item.get("text", ""))

    elif t == "progress":

        for field in ("label", "value", "cap", "note"):

            if block.get(field):

                block[field] = format_number_text(block[field])

    elif t == "table":

        if block.get("head"):

            block["head"] = [format_number_text(x) for x in block["head"]]

        for row in block.get("rows", []):

            row["cells"] = [format_number_text(x) for x in row.get("cells", [])]

    elif t == "bars":

        # И подпись, и величина: разряды в «1 132 269 ₽» должны связаться неразрывной
        # шпацией так же, как везде, иначе полоса подписана числом, разорванным пополам.
        for item in block.get("items", []):

            item["label"] = format_number_text(item.get("label", ""))

            item["value"] = format_number_text(item.get("value", ""))

    elif t == "kpi_row":

        # KPI-цифры — главный потребитель типографики: шпация разрядов, узкий ₽.

        for item in block.get("items", []):

            item["value"] = format_number_text(item.get("value", ""))

            item["label"] = format_number_text(item.get("label", ""))

    elif t == "cta":

        block["text"] = format_number_text(block.get("text", ""))

    elif t == "callout":

        # Число выноски — главное, ради чего элемент существует: разряды и знак валюты

        # обязаны быть набраны так же, как везде в колоде.

        block["value"] = format_number_text(block.get("value", ""))

        block["caption"] = format_number_text(block.get("caption", ""))





def _fmt_slide_source(slide):
    """Подвал с источником — тот же текст автора: числа в нём набираются по тем же правилам."""
    if slide.get("source"):
        slide["source"] = format_number_text(slide["source"])


def format_numbers_in_slides(slides):

    """Вернуть КОПИЮ списка слайдов с отформатированными числами (исходник не мутируем)."""

    out = copy.deepcopy(slides)

    for slide in out:

        _fmt_slide_source(slide)

        for block in slide.get("blocks", []):

            _fmt_block(block)

    return out





def format_numbers_in_spec(spec):

    """Вернуть КОПИЮ спеки с отформатированными числами во всех слайдах."""

    return {**spec, "slides": format_numbers_in_slides(spec.get("slides", []))}

