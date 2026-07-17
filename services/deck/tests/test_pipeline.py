"""Пайплайн композитор→движок на ФЕЙКАХ (реальный polza запрещён).

Покрываем механику CC-04, а не сеть:
- compose: невалидный JSON / пропажа слов автора -> ретрай с причиной В КОНТЕКСТЕ; usage копится;
- app._compose_and_render: провал дизайн-кода (CompositionError) -> переразложить,
  причём точная ошибка Canvas уходит композитору в prior_error (п.2 Сани).
"""
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "pipeline"))

import app  # noqa: E402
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


# ---------------------------------------------- app: внешний retry на CompositionError

def test_compose_render_external_retry_feeds_canvas_error(monkeypatch, tmp_path):
    # Первая спека роняет дизайн-код (центр-перегруз), вторая — валидна.
    from engine.brand import CompositionError

    overloaded = {
        "slides": [{"bg": "dark", "anchor": "center", "blocks": [
            {"type": "heading", "role": "hero", "text": "Очень длинный тяжёлый заголовок в много строк подряд", "span": 10, "gap": 40},
            {"type": "heading", "role": "display", "text": "И крупный подзаголовок для перегруза центра слайда", "span": 10, "gap": 40},
            {"type": "heading", "role": "h1", "text": "И третий тяжёлый блок выталкивает стек за поле", "span": 10, "gap": 40},
            {"type": "text", "role": "body", "content": "Хвост, добивающий переполнение.", "span": 8},
        ]}]
    }
    seen_prior = []
    specs = [overloaded, GOOD_SPEC]

    def fake_compose(cleaned, photos=None, mode="live", prior_error=None, usage_out=None):
        seen_prior.append(prior_error)
        if usage_out is not None:
            usage_out["cost_rub"] = (usage_out.get("cost_rub") or 0) + 0.5
        return specs[len(seen_prior) - 1]

    monkeypatch.setattr(app, "compose", fake_compose)

    work = tmp_path / "work"
    work.mkdir()
    out = tmp_path / "deck.pptx"
    usage = {}
    result = app._compose_and_render(AUTHOR, [], "live", out, work, usage)

    assert result["slides"] == 1
    assert out.is_file()
    assert len(seen_prior) == 2, "должна быть вторая попытка после CompositionError"
    assert seen_prior[0] is None
    assert seen_prior[1] and "поле" in seen_prior[1], "ошибка Canvas должна уйти в prior_error"
    assert usage["cost_rub"] == 1.0


def test_compose_render_raises_after_attempts(monkeypatch, tmp_path):
    from engine.brand import CompositionError

    overloaded = {
        "slides": [{"bg": "dark", "anchor": "center", "blocks": [
            {"type": "heading", "role": "hero", "text": "Очень длинный тяжёлый заголовок в много строк подряд", "span": 10, "gap": 40},
            {"type": "heading", "role": "display", "text": "И крупный подзаголовок для перегруза центра слайда", "span": 10, "gap": 40},
            {"type": "heading", "role": "h1", "text": "И третий тяжёлый блок выталкивает стек за поле", "span": 10, "gap": 40},
            {"type": "text", "role": "body", "content": "Хвост, добивающий переполнение.", "span": 8},
        ]}]
    }
    monkeypatch.setattr(app, "compose", lambda *a, **k: overloaded)
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(CompositionError):
        app._compose_and_render(AUTHOR, [], "live", tmp_path / "d.pptx", work, {})
