"""Пайплайн композитор→движок на ФЕЙКАХ (реальный polza запрещён).

Покрываем механику, а не сеть:
- compose: невалидный JSON / пропажа слов автора -> ретрай с причиной В КОНТЕКСТЕ; usage копится;
- build_deck (CC-05): пер-слайдовый ретрай — падение одного слайда чинит ТОЛЬКО его,
  соседи целы; после N попыток — честный DeckBuildError с id слайда;
- recompose_slide: пересборка одного слайда сохраняет его дословный текст.
"""
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "pipeline"))

from pipeline import compose as compose_mod  # noqa: E402

AUTHOR = "Проверки бинарны. Критерий приёмки отвечает да или нет."

GOOD_SPEC = {
    "slides": [
        {
            "bg": "dark", "anchor": "center",
            "blocks": [
                {"type": "eyebrow", "text": "УСТРОЙСТВО ШАГА", "color": "accent", "gap": 24},
                {"type": "heading", "role": "hero", "text": "Проверки бинарны",
                 "color": "strong", "span": 11, "gap": 40},
                {"type": "text", "role": "body",
                 "content": "Критерий приёмки отвечает да или нет.", "color": "body", "span": 7},
            ],
        }
    ]
}


# ------------------------------------------------------------- фейковый OpenAI

class _FakeResp:
    def __init__(self, content, usage):
        self.choices = [type("C", (), {"message": type("M", (), {"content": content})()})()]
        self._usage = usage

    def model_dump(self):
        return {"usage": self._usage}


class _FakeCompletions:
    def __init__(self, contents):
        self._contents = list(contents)
        self.calls = []

    def create(self, model, messages, temperature):
        self.calls.append(messages)
        content = self._contents.pop(0)
        return _FakeResp(content, {"prompt_tokens": 10, "completion_tokens": 20, "cost_rub": 0.5})


class _FakeClient:
    def __init__(self, contents):
        self.completions = _FakeCompletions(contents)
        self.chat = type("Chat", (), {"completions": self.completions})()


def _patch_client(monkeypatch, contents):
    client = _FakeClient(contents)
    monkeypatch.setattr(compose_mod, "_client", lambda: client)
    return client


# ------------------------------------------------------------------ compose

def test_compose_returns_valid_spec_first_try(monkeypatch):
    client = _patch_client(monkeypatch, [json.dumps(GOOD_SPEC, ensure_ascii=False)])
    usage = {}
    spec = compose_mod.compose(AUTHOR, mode="live", usage_out=usage)
    assert spec == GOOD_SPEC
    assert len(client.chat.completions.calls) == 1
    assert usage["cost_rub"] == 0.5


def test_compose_retries_on_missing_author_word_and_passes_reason(monkeypatch):
    # 1-я попытка теряет слово «приёмки»; страж дословности должен уйти в ретрай.
    bad = json.loads(json.dumps(GOOD_SPEC))
    bad["slides"][0]["blocks"][2]["content"] = "Критерий отвечает да или нет."
    client = _patch_client(
        monkeypatch,
        [json.dumps(bad, ensure_ascii=False), json.dumps(GOOD_SPEC, ensure_ascii=False)],
    )
    usage = {}
    spec = compose_mod.compose(AUTHOR, mode="live", usage_out=usage)
    assert spec == GOOD_SPEC
    assert len(client.chat.completions.calls) == 2, "должна быть вторая попытка"
    # причина ушла в контекст: во 2-м запросе есть претензия про дословность
    retry_user_msg = client.chat.completions.calls[1][-1]["content"]
    assert "ДОСЛОВНОСТЬ" in retry_user_msg and "приёмки" in retry_user_msg
    assert usage["prompt_tokens"] == 20  # 10 + 10 по обеим попыткам


def test_compose_retries_on_invalid_json(monkeypatch):
    client = _patch_client(
        monkeypatch, ["это не JSON вовсе", json.dumps(GOOD_SPEC, ensure_ascii=False)]
    )
    spec = compose_mod.compose(AUTHOR, mode="live")
    assert spec == GOOD_SPEC
    assert len(client.chat.completions.calls) == 2


def test_compose_raises_after_two_invalid_json(monkeypatch):
    _patch_client(monkeypatch, ["не json", "снова не json"])
    with pytest.raises(RuntimeError, match="невалидный JSON дважды"):
        compose_mod.compose(AUTHOR, mode="live")


def test_compose_passes_prior_error_into_first_prompt(monkeypatch):
    client = _patch_client(monkeypatch, [json.dumps(GOOD_SPEC, ensure_ascii=False)])
    compose_mod.compose(AUTHOR, mode="live", prior_error="слайд 3 перегружен на 67px — раздели")
    first_user_msg = client.chat.completions.calls[0][-1]["content"]
    assert "перегружен на 67px" in first_user_msg


# ------------------------------------------- build_deck: пер-слайдовый ретрай (CC-05)

from pipeline import build as build_mod  # noqa: E402

# CC-13 Ф0: перегруз ЗАГОЛОВКАМИ движок чинит сам (понижает подчинённые роли), поэтому
# для проверки платного пути нужен слайд, который ремонту не поддаётся: сплошной абзац —
# ролей для понижения нет, делить нечего, ужимать нечего.
_UNREPAIRABLE = {"bg": "light", "anchor": "top", "blocks": [
    {"type": "heading", "role": "h2", "text": "Заголовок", "gap": 24},
    {"type": "text", "role": "lead",
     "content": "Сплошной абзац без единой точки разрыва, который нельзя ни поделить, "
                "ни ужать. " * 40},
]}

_OVERLOADED = {"bg": "dark", "anchor": "center", "blocks": [
    {"type": "heading", "role": "hero", "text": "Очень длинный тяжёлый заголовок в много строк подряд", "span": 10, "gap": 40},
    {"type": "heading", "role": "display", "text": "И крупный подзаголовок для перегруза центра слайда", "span": 10, "gap": 40},
    {"type": "heading", "role": "h1", "text": "И третий тяжёлый блок выталкивает стек за поле", "span": 10, "gap": 40},
    {"type": "text", "role": "body", "content": "Хвост, добивающий переполнение.", "span": 8},
]}


def _valid_slide(txt):
    return {"bg": "light", "anchor": "top", "blocks": [
        {"type": "eyebrow", "text": "РАЗДЕЛ", "color": "accent", "gap": 24},
        {"type": "heading", "role": "h1", "text": txt, "color": "strong", "span": 9, "gap": 30},
        {"type": "text", "role": "body", "content": "короткий пояснительный текст здесь", "color": "body", "span": 7},
    ]}


def test_engine_repairs_for_free_instead_of_paying_for_a_recompose(monkeypatch, tmp_path):
    """CC-13 Ф0, ГЛАВНОЕ: то, что движок умеет починить сам, не должно стоить денег.

    До этой правки порядок был обратным — две платные пересборки, и лишь потом ремонт.
    За три живых прогона Ф5 ремонт не вызвался НИ РАЗУ, а 60% бюджета ушло на работу,
    которую код делает даром.
    """
    deck = {"slides": [_valid_slide("Раз"), dict(_OVERLOADED), _valid_slide("Три")]}
    monkeypatch.setattr(build_mod, "compose", lambda *a, **k: deck)
    monkeypatch.setattr(build_mod, "plan_outline", lambda *a, **k: None)
    paid = []
    monkeypatch.setattr(build_mod, "recompose_slide",
                        lambda *a, **k: paid.append(1) or [_valid_slide("Платно")])

    usage = {}
    result = build_mod.build_deck("текст", [], "live", tmp_path / "d.pptx", str(tmp_path), usage)
    assert not paid, "перегруженный заголовками слайд обязан чиниться движком, а не деньгами"
    assert not usage.get("cost_rub"), "прогон не должен стоить ничего"

    # CC-13 Ф2 сдвинул починку РАНЬШЕ по конвейеру: кегли подбирает форма замером, поэтому
    # перегруз тремя заголовками теперь не доходит ни до ремонта, ни до пересборки — он
    # просто не возникает. Метрика «закрыто бесплатно» и есть то, что мы защищаем.
    stats = result["build_stats"]
    assert stats["slides_recomposed"] == 0, "за форму платить не должны"
    assert stats["free_rate"] == 1.0, "вся колода закрыта бесплатно"


def test_build_deck_per_slide_retry_fixes_only_failing_slide(monkeypatch, tmp_path):
    good1, good3 = _valid_slide("Первый раздел"), _valid_slide("Третий раздел")
    deck = {"slides": [good1, dict(_UNREPAIRABLE), good3]}
    monkeypatch.setattr(build_mod, "compose", lambda *a, **k: deck)
    monkeypatch.setattr(build_mod, "plan_outline", lambda *a, **k: None)  # Фаза A вне этого теста

    calls = []

    def fake_recompose(slide, error, ctx, idx, total, mode="live", usage_out=None):
        calls.append((idx, error))
        if usage_out is not None:
            usage_out["cost_rub"] = (usage_out.get("cost_rub") or 0) + 0.2
        return [_valid_slide("Починенный второй")]

    monkeypatch.setattr(build_mod, "recompose_slide", fake_recompose)

    out = tmp_path / "deck.pptx"
    usage = {}
    result = build_mod.build_deck("текст", [], "live", out, str(tmp_path), usage)

    assert result["slides"] == 3
    assert out.is_file()
    # Пересобран ТОЛЬКО упавший слайд (2), соседи не трогались.
    assert len(calls) == 1 and calls[0][0] == 2, f"ожидалась одна пересборка слайда 2, было {calls}"
    assert "поле" in calls[0][1], "ошибка Canvas должна уйти в пересборку"
    assert usage["cost_rub"] == 0.2


def test_build_deck_split_grows_deck(monkeypatch, tmp_path):
    # Пересборка РАЗБИВАЕТ упавший слайд на два — колода растёт, соседи целы.
    # Слайд взят неремонтируемый: иначе движок починит его бесплатно и до пересборки
    # дело не дойдёт (CC-13 Ф0).
    deck = {"slides": [_valid_slide("Раз"), dict(_UNREPAIRABLE), _valid_slide("Три")]}
    monkeypatch.setattr(build_mod, "compose", lambda *a, **k: deck)
    monkeypatch.setattr(build_mod, "plan_outline", lambda *a, **k: None)
    monkeypatch.setattr(build_mod, "recompose_slide",
                        lambda *a, **k: [_valid_slide("Второй-А"), _valid_slide("Второй-Б")])
    result = build_mod.build_deck("текст", [], "live", tmp_path / "d.pptx", str(tmp_path), {})
    assert result["slides"] == 4, "разбивка одного слайда на два должна дать 4 слайда из 3"


def test_build_deck_all_valid_no_recompose(monkeypatch, tmp_path):
    deck = {"slides": [_valid_slide("Раз"), _valid_slide("Два")]}
    monkeypatch.setattr(build_mod, "compose", lambda *a, **k: deck)
    monkeypatch.setattr(build_mod, "plan_outline", lambda *a, **k: None)
    called = []
    monkeypatch.setattr(build_mod, "recompose_slide", lambda *a, **k: called.append(1))
    result = build_mod.build_deck("текст", [], "live", tmp_path / "d.pptx", str(tmp_path), {})
    assert result["slides"] == 2
    assert not called, "валидная колода не должна дёргать пересборку"


_OVERLOADED_LIST = {"bg": "light", "anchor": "top", "blocks": [
    {"type": "heading", "role": "h1", "text": "Сквозные правила метода", "gap": 40},
    {"type": "text", "role": "body", "content": "Поверх шагов действуют правила:", "gap": 24},
    {"type": "list", "role": "body", "items": [
        "Источник правды — прямое свидетельство, а не пересказ из чьего-то изложения как бывает обычно в жизни.",
        "Сначала как есть, потом как должно быть, и только затем проектируем целевой рабочий процесс шаг за шагом.",
        "Сквозная связь: каждое требование вытекает из боли, каждая задача из требования, каждая проверка из задачи.",
        "Проверки бинарны, критерий приёмки отвечает да или нет без пространных обсуждений промежуточного итога.",
        "Единичный пример не опровергает правило о поведении подавляющего большинства реальных случаев на практике.",
        "Два слоя: агент закрывает механику процесса, а культуру и последствия закрывает отдельное руководство.",
    ]},
]}


def test_build_deck_names_the_slide_it_could_not_lay_out(monkeypatch, tmp_path):
    """Неразложимый слайд НАЗЫВАЕТСЯ, но колоду с собой не уносит (CC-33).

    До этого сборка падала целиком: на живых прогонах аналитики так сгорала оплаченная
    работа за 25 и 63 рубля. Требование осталось прежним — брак не выдаётся молча, —
    но исполняется иначе: слайд собирается простым потоком и помечается в отчёте.

    «Неразложимым» служит сплошной абзац: ролей для понижения у него нет, делить нечего,
    ужимать нечего.
    """
    unfixable = {"bg": "light", "anchor": "top", "blocks": [
        {"type": "heading", "role": "h2", "text": "Заголовок", "gap": 24},
        {"type": "text", "role": "lead", "content": "Сплошной абзац без единой точки "
                                                    "разрыва, который невозможно ни "
                                                    "поделить, ни ужать. " * 40},
    ]}
    deck = {"slides": [_valid_slide("Раз"), dict(unfixable), _valid_slide("Три")]}
    monkeypatch.setattr(build_mod, "compose", lambda *a, **k: deck)
    monkeypatch.setattr(build_mod, "plan_outline", lambda *a, **k: None)
    monkeypatch.setattr(build_mod, "recompose_slide", lambda *a, **k: [dict(unfixable)])

    out = tmp_path / "d.pptx"
    result = build_mod.build_deck("текст", [], "live", out, str(tmp_path), {})

    assert out.is_file(), "колода обязана быть отдана"
    assert [item["slide"] for item in result["simplified"]] == [2], result["simplified"]
    assert any("Слайд 2 собран упрощённо" in w for w in result["warnings"]), result["warnings"]


def test_build_deck_repairs_when_recompose_exhausted(monkeypatch, tmp_path):
    # CC-08: recompose (LLM) не дожал перегруженный СПИСОК за N попыток -> детерминированный
    # ремонт разбивает его на два, сборка ЗАВЕРШАЕТСЯ без DeckBuildError.
    deck = {"slides": [_valid_slide("Раз"), dict(_OVERLOADED_LIST), _valid_slide("Три")]}
    monkeypatch.setattr(build_mod, "compose", lambda *a, **k: deck)
    monkeypatch.setattr(build_mod, "plan_outline", lambda *a, **k: None)
    # LLM-пересборка бесполезна (возвращает тот же перегруз). Без ремонта здесь был бы
    # DeckBuildError; с ремонтом (CC-08) сборка ЗАВЕРШАЕТСЯ (компактизацией или разбивкой).
    monkeypatch.setattr(build_mod, "recompose_slide", lambda *a, **k: [dict(_OVERLOADED_LIST)])
    result = build_mod.build_deck("текст", [], "live", tmp_path / "d.pptx", str(tmp_path), {})
    assert result["slides"] >= 3, "ремонт довёл сборку до конца без DeckBuildError"
    assert (tmp_path / "d.pptx").is_file()


# --------------------------------------------- двухфазность (CC-07): план -> вёрстка

VALID_OUTLINE = {
    "style": "nouns",
    "slides": [
        {"title": "Устройство шага", "type": "section"},
        {"title": "Проверки", "type": "text"},
    ],
}


def test_plan_outline_returns_valid_outline(monkeypatch):
    client = _patch_client(monkeypatch, [json.dumps(VALID_OUTLINE, ensure_ascii=False)])
    usage = {}
    outline = compose_mod.plan_outline(AUTHOR, mode="live", usage_out=usage)
    assert outline == VALID_OUTLINE
    assert len(client.chat.completions.calls) == 1
    assert usage["cost_rub"] == 0.5


def test_plan_outline_retries_on_invalid_schema_then_valid(monkeypatch):
    # 1-я попытка: невалидный тип слайда — схема плана отвергает, уходит в ретрай.
    bad = {"style": "nouns", "slides": [{"title": "X", "type": "диаграмма"}]}
    client = _patch_client(
        monkeypatch,
        [json.dumps(bad, ensure_ascii=False), json.dumps(VALID_OUTLINE, ensure_ascii=False)],
    )
    outline = compose_mod.plan_outline(AUTHOR, mode="live")
    assert outline == VALID_OUTLINE
    assert len(client.chat.completions.calls) == 2


def test_plan_outline_raises_after_two_invalid(monkeypatch):
    _patch_client(monkeypatch, ["не json", "снова не json"])
    with pytest.raises(RuntimeError, match="невалидный JSON дважды"):
        compose_mod.plan_outline(AUTHOR, mode="live")


def test_compose_threads_outline_into_prompt(monkeypatch):
    client = _patch_client(monkeypatch, [json.dumps(GOOD_SPEC, ensure_ascii=False)])
    compose_mod.compose(AUTHOR, mode="live", outline=VALID_OUTLINE)
    user_msg = client.chat.completions.calls[0][-1]["content"]
    assert "План колоды" in user_msg
    assert "Устройство шага" in user_msg, "заголовок из плана должен уйти в промпт вёрстки"


def test_build_deck_two_phase_plan_precedes_layout(monkeypatch, tmp_path):
    # План (Фаза A) предшествует вёрстке, его результат уходит в compose, plan.json дампится.
    monkeypatch.setattr(build_mod, "plan_outline", lambda *a, **k: VALID_OUTLINE)
    seen = {}

    def fake_compose(cleaned, photos=None, mode="live", usage_out=None, outline=None, **k):
        seen["outline"] = outline
        return {"slides": [_valid_slide("Раз")]}

    monkeypatch.setattr(build_mod, "compose", fake_compose)
    monkeypatch.setattr(build_mod, "recompose_slide", lambda *a, **k: [])
    build_mod.build_deck("текст", [], "live", tmp_path / "d.pptx", str(tmp_path), {},
                         debug_dir=str(tmp_path))
    assert seen["outline"] == VALID_OUTLINE, "вёрстка должна получить план Фазы A"
    assert (tmp_path / "plan.json").is_file(), "план должен сдампиться для инспекции (Acceptance #2)"


def test_build_deck_degrades_when_plan_fails(monkeypatch, tmp_path):
    # Фаза A упала — job не теряется: верстаем однофазно (outline=None).
    def boom(*a, **k):
        raise RuntimeError("план не удался")

    monkeypatch.setattr(build_mod, "plan_outline", boom)
    seen = {}

    def fake_compose(cleaned, photos=None, mode="live", usage_out=None, outline=None, **k):
        seen["outline"] = outline
        return {"slides": [_valid_slide("Раз")]}

    monkeypatch.setattr(build_mod, "compose", fake_compose)
    monkeypatch.setattr(build_mod, "recompose_slide", lambda *a, **k: [])
    result = build_mod.build_deck("текст", [], "live", tmp_path / "d.pptx", str(tmp_path), {})
    assert seen["outline"] is None, "деградация: вёрстка без плана"
    assert result["slides"] == 1, "колода всё равно собралась"


def test_recompose_slide_preserves_verbatim(monkeypatch):
    orig = {"bg": "dark", "anchor": "top", "blocks": [
        {"type": "heading", "role": "h2", "text": "Проверки бинарны"},
        {"type": "text", "role": "body", "content": "Критерий приёмки отвечает да или нет"},
    ]}
    # 1-я пересборка теряет «приёмки»; страж дословности слайда гонит на 2-ю.
    dropped = json.loads(json.dumps(orig))
    dropped["blocks"][1]["content"] = "Критерий отвечает да или нет"
    fixed = json.loads(json.dumps(orig))
    fixed["bg"] = "light"  # другая раскладка, тот же текст
    client = _patch_client(monkeypatch, [
        json.dumps(dropped, ensure_ascii=False), json.dumps(fixed, ensure_ascii=False),
    ])
    slides = compose_mod.recompose_slide(orig, "слайд перегружен", index=2, total=5, usage_out={})
    assert slides[0]["bg"] == "light"
    assert len(client.chat.completions.calls) == 2
    retry_msg = client.chat.completions.calls[1][-1]["content"]
    assert "ДОСЛОВНОСТЬ" in retry_msg and "приёмки" in retry_msg


def test_slide_marker_does_not_dictate_the_deck_size():
    """«СЛАЙД 5» — служебная разметка порядка, а не закон «здесь ровно один слайд».

    Планировщик читал такой заголовок как волю автора и выдавал ровно столько слайдов,
    сколько разделов в исходнике, — сколько бы правил о делении ни стояло в промпте
    (замер CC-23б: 18 против 25 на том же тексте без маркеров).
    """
    from clean import clean
    text = "СЛАЙД 5. Дашборды\nЗаголовок: Вы узнаёте о провале плана\n\nСЛАЙД 6\nКрупная цифра: 12 992 031 ₽"
    out = clean(text)
    assert "СЛАЙД 5" not in out and "СЛАЙД 6" not in out
    # Подпись раздела и слова автора остаются на месте.
    assert "Дашборды" in out
    assert "Вы узнаёте о провале плана" in out
    assert "12 992 031 ₽" in out


# ------------------------------------------- CC-27 Ф0: пересборка не роняет колоду

def _slide_without_roles(txt):
    """Слайд ровно в том виде, в каком его вернула модель на живом прогоне CC-26:
    осмысленный, валидный по схеме — и без единой ступени кегля, потому что ступени
    назначает форма, а не композитор."""
    return {"blocks": [
        {"type": "heading", "text": txt},
        {"type": "text", "content": "Абзац, у которого нет и не должно быть роли от модели."},
    ]}


def test_missing_role_is_a_claim_not_a_crash():
    """Репро блокера CC-26: спека валидна по схеме, но роль не проставлена.

    Раньше замер падал голым `KeyError: 'role'` из середины укладки — колода рушилась
    целиком после оплаченного планирования. Теперь это претензия дизайн-кода, а такую
    сборка умеет пережить: слайд уходит на ремонт или пересборку.
    """
    from engine.brand import CompositionError
    from engine.measure import validate_spec
    from engine.layout import measure_block

    spec = {"slides": [_slide_without_roles("Заголовок без ступени")]}
    validate_spec(spec)                       # схема довольна — роль в ней необязательна
    with pytest.raises(CompositionError, match="role"):
        measure_block(spec["slides"][0]["blocks"][1], 800)


def test_html_does_not_quietly_invent_a_type_step():
    """Шаблон не имеет права подставить «разумный кегль» вместо отсутствующего.

    Молчаливый дефолт — это и есть то, из-за чего причина падения CC-26 пряталась:
    колода собралась бы не той типографикой и никто бы не узнал.
    """
    from engine.brand import CompositionError
    from engine.html import deck_html

    with pytest.raises(CompositionError, match="role"):
        deck_html({"slides": [_slide_without_roles("Без ступени")]}, embed_fonts=False)


def test_recomposed_slide_goes_through_form_like_every_other(monkeypatch, tmp_path):
    """Слайд, вернувшийся от модели, проходит форму НАРАВНЕ с остальными.

    Живой прогон CC-26: пересобранный слайд миновал форму, приезжал без ступеней и ронял
    сборку. Здесь модель возвращает ровно такой слайд — колода обязана собраться, а у
    вернувшихся блоков обязаны появиться ступени кегля.
    """
    from pipeline import build as build_mod

    deck = {"slides": [_valid_slide("Раз"), dict(_UNREPAIRABLE), _valid_slide("Три")]}
    monkeypatch.setattr(build_mod, "compose", lambda *a, **k: deck)
    monkeypatch.setattr(build_mod, "plan_outline", lambda *a, **k: None)
    monkeypatch.setattr(build_mod, "repair_slide",
                        lambda *a, **k: (_ for _ in ()).throw(build_mod.RepairFailed("не мой случай")))
    monkeypatch.setattr(build_mod, "recompose_slide",
                        lambda *a, **k: [_slide_without_roles("Пересобранный без ступеней")])

    out = tmp_path / "deck.pptx"
    result = build_mod.build_deck("текст", [], "live", out, str(tmp_path), {})
    assert out.is_file(), "колода обязана собраться, а не упасть на слайде без ступеней"
    assert result["build_stats"]["slides_recomposed"] == 1


# ------------------------------------- CC-33: колода отдаётся даже с неразложимым слайдом

_IMPOSSIBLE = {"bg": "light", "blocks": [
    {"type": "heading", "role": "h2", "text": "Слайд, который не разложить"},
    {"type": "text", "role": "body",
     "content": "Стена текста без единой точки разрыва, которую нельзя ни поделить, "
                "ни ужать, ни разложить никакой раскладкой. " * 30},
]}


def test_deck_is_delivered_with_a_simplified_slide_instead_of_failing(monkeypatch, tmp_path):
    """Один неразложенный слайд больше не уносит с собой всю оплаченную работу.

    Живые прогоны аналитики (CC-32): сборка падала на слайде 24/43 и 3/8, и вместе с ней
    сгорали 63 и 25 рублей уже сделанной работы. Теперь колода отдаётся целиком: слайд,
    который не взяли ни перебор, ни ремонт, ни пересборка, собирается простым потоком —
    и об этом сказано вслух, а не замолчано.
    """
    from pipeline import build as build_mod

    deck = {"slides": [_valid_slide("Раз"), dict(_IMPOSSIBLE), _valid_slide("Три")]}
    monkeypatch.setattr(build_mod, "compose", lambda *a, **k: deck)
    monkeypatch.setattr(build_mod, "plan_outline", lambda *a, **k: None)
    monkeypatch.setattr(build_mod, "repair_slide",
                        lambda *a, **k: (_ for _ in ()).throw(build_mod.RepairFailed("не мой случай")))
    # Модель тоже не справляется: возвращает тот же неподъёмный слайд.
    monkeypatch.setattr(build_mod, "recompose_slide", lambda *a, **k: [dict(_IMPOSSIBLE)])

    out = tmp_path / "deck.pptx"
    result = build_mod.build_deck("текст", [], "live", out, str(tmp_path), {})

    assert out.is_file(), "колода обязана быть отдана"
    assert result["simplified"], "упрощённый слайд должен быть назван"
    assert any("собран упрощённо" in w for w in result["warnings"]), result["warnings"]
    # Слова автора при упрощении не теряются.
    from pipeline.verbatim import collect_author_text
    assert "Стена текста" in collect_author_text({"slides": [_IMPOSSIBLE]})


def test_simplified_slide_keeps_the_authors_words_from_data_blocks():
    """Упрощение разворачивает блоки данных в текст, а не выбрасывает их.

    Таблица, полосы и расход требуют раскладки — именно её движок и не осилил. Но слова
    и величины автора обязаны остаться на слайде: их сверяет дословность.
    """
    from pipeline.build import plain_slide
    from pipeline.verbatim import collect_author_text

    rich = {"bg": "chalk", "layout": "split", "blocks": [
        {"type": "heading", "role": "h2", "text": "Смета"},
        {"type": "table", "head": ["Наименование", "Стоимость"],
         "rows": [{"cells": ["Витражи и двери", "4 015 635"]}]},
        {"type": "progress", "label": "Оплата материалов", "value": "2 810 945", "cap": "4 015 635"},
        {"type": "shot", "source": "нет.png"},
    ]}
    plain = plain_slide({**rich, "source": "Источник: О.К.Н.А. Маркетинг, 2024"})
    assert plain["layout"] == "flow"
    # Атрибуция не зависит от того, удалось ли разложить слайд.
    assert plain["source"] == "Источник: О.К.Н.А. Маркетинг, 2024"
    text = collect_author_text({"slides": [plain]})
    for probe in ("Витражи", "4 015 635", "Оплата материалов", "2 810 945"):
        assert probe in text, probe
    assert all(b["type"] != "shot" for b in plain["blocks"]), "медиа требует раскладки"
