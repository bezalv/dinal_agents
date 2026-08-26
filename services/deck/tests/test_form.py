#!/usr/bin/env python3
"""Форма — зона движка (CC-13 Ф2/Ф2б).

Здесь проверяется не «красиво ли», а два инженерных утверждения:
поля формы действительно сняты у модели и действительно назначены движком,
и кегль заголовка выбирается ПО ФУНКЦИИ блока, а не по максимуму влезания.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.brand import DOMINANCE_REQUIRED_ABOVE, TYPE  # noqa: E402
from pipeline.form import (  # noqa: E402
    HEADING_SCALE,
    TAKEN_FIELDS,
    apply_form,
    assign_roles,
    strip_form_fields,
)


def _size(spec, slide=0, type_="heading"):
    for b in spec["slides"][slide]["blocks"]:
        if b.get("type") == type_:
            return TYPE[b["role"]]["size"]
    raise AssertionError("нет блока %s" % type_)


def _role(spec, slide=0, type_="heading"):
    for b in spec["slides"][slide]["blocks"]:
        if b.get("type") == type_:
            return b["role"]
    raise AssertionError("нет блока %s" % type_)


# --------------------------------------------------------------- снятые поля

def test_form_fields_are_stripped_and_counted():
    spec = {"slides": [{
        "bg": "dark", "anchor": "top",
        "blocks": [{"type": "heading", "text": "Заголовок", "role": "hero",
                    "col": 0, "span": 6, "gap": 40}],
    }]}
    out, counter = strip_form_fields(spec)
    block = out["slides"][0]["blocks"][0]
    for field in TAKEN_FIELDS:
        assert field not in block and field not in out["slides"][0], field
        assert counter[field] == 1, field
    # исходная спека не тронута — счётчик метрика, а не побочный эффект
    assert spec["slides"][0]["bg"] == "dark"


def test_taken_fields_are_reassigned_by_engine():
    """Забрать поле и не назначить — хуже, чем не забирать: контент слипается."""
    spec = {"slides": [{"blocks": [
        {"type": "heading", "text": "Первый", "role": "hero", "gap": 10},
        {"type": "text", "content": "Тело слайда, достаточно длинное чтобы измеряться."},
    ]}]}
    out, _ = apply_form(spec)
    assert out["slides"][0].get("bg"), "фон обязан быть назначен движком"
    assert out["slides"][0]["blocks"][0].get("gap"), "интервал обязан быть назначен движком"
    assert all(b.get("role") for b in out["slides"][0]["blocks"]), "роли обязаны быть назначены"


# --------------------------------------------------------------- кегль по функции

def test_heading_over_content_is_navigational():
    """Есть разбор — заголовок ему служит, а не спорит с ним по величине."""
    spec = {"slides": [{"blocks": [
        {"type": "heading", "text": "Техника продаж двигает доверие клиента."},
        {"type": "fields", "items": [
            {"label": "Было", "text": "−9 доверия за реплику без техники"},
            {"label": "Стало", "text": "+6,3 доверия по методу"},
        ]},
    ]}]}
    out = assign_roles(spec)
    assert _role(out) == "h2"


def test_statement_slide_keeps_its_heading_large():
    """Нет содержания — заголовок И ЕСТЬ объект слайда."""
    spec = {"slides": [{"blocks": [
        {"type": "heading", "text": "Дело не в том, что менеджеры мало продают."},
    ]}]}
    out = assign_roles(spec)
    assert _role(out) == "display"


def test_cta_does_not_demote_the_heading():
    """Кнопка — действие, а не содержание: финальный вопрос остаётся главным."""
    spec = {"slides": [{"blocks": [
        {"type": "heading", "text": "Хотите, чтобы так было у вас?"},
        {"type": "cta", "text": "Разобрать вашу воронку"},
    ]}]}
    assert _role(assign_roles(spec)) == "display"


def test_short_mark_gets_the_largest_size():
    """Номер раздела — знак, а не фраза: ему открыт самый крупный кегль."""
    spec = {"slides": [{"blocks": [
        {"type": "heading", "text": "01"},
        {"type": "heading", "text": "Дашборды CRM"},
        {"type": "text", "content": "Управлять по факту, а не по ощущениям."},
    ]}]}
    assert _role(assign_roles(spec)) == "hero"


def test_long_heading_is_not_treated_as_a_mark():
    spec = {"slides": [{"blocks": [
        {"type": "heading", "text": "Мы разбираем воронку по шагам и считаем деньги"},
    ]}]}
    assert _role(assign_roles(spec)) != "hero"


def test_fit_only_lowers_never_raises():
    """Влезание — ограничение, а не цель: длинный заголовок опускается ниже старта,
    но короткий не поднимается выше того, что ему положено по функции."""
    short = {"slides": [{"blocks": [
        {"type": "heading", "text": "Коротко и ясно про рост"},
        {"type": "list", "items": ["раз", "два", "три"]},
    ]}]}
    role = _role(assign_roles(short))
    assert HEADING_SCALE.index(role) >= HEADING_SCALE.index("h2"), role


# --------------------------------------------------------------- доминанта доказательства

def test_evidence_outranks_the_heading():
    """Число — то, ради чего слайд сделан. Заголовок не может весить столько же."""
    spec = {"slides": [{"blocks": [
        {"type": "number", "text": "12 992 031 ₽"},
        {"type": "heading", "text": "заморожено в 60 зависших сделках"},
    ]}]}
    out = assign_roles(spec)
    assert _size(out, type_="number") >= _size(out, type_="heading") * 1.5


def test_heading_is_not_dropped_below_the_hierarchy_threshold():
    """Понижать заголовок «пока не влезет» нельзя, если доминанту принять некому.

    Ниже DOMINANCE_REQUIRED_ABOVE проверка иерархии отключается — слайд становится
    формально чистым и фактически плоским. Заголовок здесь длинный: максимизация
    опускала его до h3 (28) рядом с текстом 22, доминанта 1.3.
    """
    spec = {"slides": [{"blocks": [
        {"type": "heading", "text": "Техника продаж двигает доверие клиента. И это видно в цифрах."},
        {"type": "fields", "items": [
            {"label": "Было", "text": "−9 доверия за реплику, когда менеджер говорит без техники"},
            {"label": "Стало", "text": "+6,3 доверия, когда работает по методу: присоединение + диагностика"},
        ]},
        {"type": "text", "content": "Честно: пока это пилот на 35 сессиях."},
    ]}]}
    out = apply_form(spec)[0]
    assert TYPE[_role(out)]["size"] >= DOMINANCE_REQUIRED_ABOVE


def test_numbers_inside_fields_are_not_evidence():
    """Числоподобный текст внутри `fields` доминанту не принимает.

    Движок не усилит то, что не объявлено числом, — значит и ослаблять ради этого
    заголовок не должен. Тот же слайд с объявленным `kpi_row` заголовок опускает.
    """
    body = [
        {"type": "heading", "text": "Техника продаж двигает доверие клиента."},
        {"type": "fields", "items": [{"label": "Было", "text": "−9 доверия за реплику"}]},
    ]
    quiet = apply_form({"slides": [{"blocks": [
        body[0],
        {"type": "kpi_row", "items": [{"value": "−9", "label": "было"},
                                      {"value": "+6,3", "label": "стало"}]},
    ]}]})[0]
    loud = apply_form({"slides": [{"blocks": body}]})[0]
    assert TYPE[_role(loud)]["size"] > TYPE[_role(quiet)]["size"]


def test_text_yields_when_the_heading_is_held_down():
    """Под тихим заголовком лид перестаёт быть лидом.

    Заголовок здесь зажат с двух сторон: доказательство обязано быть вдвое крупнее его,
    а он — крупнее абзаца. Поднять его нельзя (сломается доминанта KPI), поэтому
    уступает текст. Проверяем именно это направление уступки.
    """
    spec = {"slides": [{"blocks": [
        {"type": "heading", "text": "Каждый третий «отказ клиента» на деле не отказ."},
        {"type": "text", "content": "Клиент был готов. Не дожали."},
        {"type": "kpi_row", "items": [
            {"value": "870", "label": "сделок"},
            {"value": "2 687", "label": "звонков"},
        ]},
    ]}]}
    out = assign_roles(spec)
    assert _role(out, type_="text") == "body", "лид обязан уступить кегль заголовку"
    assert _size(out, type_="heading") > _size(out, type_="text")


# --------------------------------------------------------------- ритм колоды

def test_dark_marks_the_edges_of_chapters():
    """Тёмный — граница главы, а не счётный лимит (CC-36).

    Прежнее правило («тёмный ровно один, и он финалу») писалось под колоду в восемнадцать
    слайдов. На двадцати пяти оно давало пробеги по пять белых подряд: начало главы ничем
    не отличалось от её середины. Теперь тёмное несёт структуру — обложка, разделы, финал.
    """
    slides = [{"blocks": [{"type": "heading", "text": "Слайд %d" % i}]} for i in range(6)]
    slides[3]["blocks"] = [{"type": "heading", "text": "02 Отказы"}]      # слайд-раздел
    slides[-1]["blocks"].append({"type": "cta", "text": "Оставить заявку"})
    out = apply_form({"slides": slides})[0]
    dark = [i for i, s in enumerate(out["slides"]) if s.get("bg") == "dark"]
    assert dark == [0, 3, len(slides) - 1], dark


def test_chapter_middles_stay_light():
    """Внутри главы тёмного нет: иначе граница перестаёт читаться как граница."""
    slides = [{"blocks": [{"type": "heading", "text": "Слайд %d" % i}]} for i in range(6)]
    out = apply_form({"slides": slides})[0]
    middles = [s.get("bg") for s in out["slides"][1:-1]]
    assert "dark" not in middles, middles


def test_short_deck_gets_no_dark_slide():
    out = apply_form({"slides": [
        {"blocks": [{"type": "heading", "text": "Раз"}]},
        {"blocks": [{"type": "heading", "text": "Два"}]},
    ]})[0]
    assert all(s.get("bg") != "dark" for s in out["slides"])


def test_shot_without_a_number_beside_it_becomes_a_showcase():
    """Улика доказывает СКАЗАННОЕ. Если на слайде нет ни числа, ни ряда цифр, доказывать
    нечего — и «улика» превращается в картинку в углу посреди пустоты.

    Зеркало правила про заголовок (CC-13 Ф2в): нельзя ужимать в улику то, что на слайде
    единственное содержание.
    """
    from pipeline.form import validate_shot_roles

    thin = {"slides": [{"blocks": [
        {"type": "eyebrow", "text": "02 · ОТКАЗЫ"},
        {"type": "heading", "role": "h3", "text": "Вердикт и скрипт реанимации"},
        {"type": "shot", "source": "a.png", "role": "evidence", "caption": "AI-анализ"}]}]}
    out = validate_shot_roles(thin)
    assert out["slides"][0]["blocks"][2]["role"] == "showcase"


def test_shot_beside_a_number_stays_an_evidence():
    """Рядом с крупной цифрой скриншот остаётся уликой: там он и правда доказательство."""
    from pipeline.form import validate_shot_roles

    proof = {"slides": [{"blocks": [
        {"type": "number", "role": "display", "text": "1 132 269 ₽"},
        {"type": "text", "role": "lead", "content": "уже вернулись в кассу."},
        {"type": "shot", "source": "b.png", "role": "evidence", "caption": "Панель"}]}]}
    out = validate_shot_roles(proof)
    assert out["slides"][0]["blocks"][2]["role"] == "evidence"


def test_panoramic_shot_cannot_be_a_thumbnail_evidence(tmp_path):
    """Панорамный скриншот в боковой зоне вырождается в ленту, а не в улику.

    Замер кульминации: зона 553 px, пропорция 3.35 — высота 165 px при минимуме
    читаемой рамки 150. Формально проходит, глазами — полоска, потерянная в углу.
    """
    from PIL import Image

    from pipeline.form import validate_shot_roles

    Image.new("RGB", (1688, 504), "white").save(tmp_path / "wide.png")
    spec = {"slides": [{"blocks": [
        {"type": "number", "role": "display", "text": "1 132 269 ₽"},
        {"type": "shot", "source": "wide.png", "role": "evidence", "caption": "Панель"}]}]}
    out = validate_shot_roles(spec, str(tmp_path))
    assert out["slides"][0]["blocks"][1]["role"] == "showcase"
