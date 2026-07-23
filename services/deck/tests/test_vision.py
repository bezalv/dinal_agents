"""Vision-классификация (CC-06 Фаза 2) на ФЕЙКАХ — реальный polza/vision в тестах ЗАПРЕЩЁН.

Покрываем механику: парс структурного ответа; retry на невалидный JSON с причиной в
контексте; битый файл -> unrecognized БЕЗ сетевого вызова; несговорчивая модель ->
unrecognized fallback (прогон жив); usage копится.
"""
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "pipeline"))

from pipeline import vision as vision_mod  # noqa: E402

_PHOTOS = _ROOT / "tests" / "fixtures" / "photos"
_DEMO = str(_PHOTOS / "demo.jpg")

GOOD = {
    "kind": "dashboard",
    "topic": "дашборд возврата отказов, реанимировано 1 132 269 ₽",
    "numbers": ["1 132 269 ₽", "10 сделок"],
    "confidence": 0.82,
}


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
        self.calls.append((model, messages))
        return _FakeResp(self._contents.pop(0),
                         {"prompt_tokens": 500, "completion_tokens": 40, "cost_rub": 0.08})


class _FakeClient:
    def __init__(self, contents):
        self.completions = _FakeCompletions(contents)
        self.chat = type("Chat", (), {"completions": self.completions})()


def _patch(monkeypatch, contents):
    client = _FakeClient(contents)
    monkeypatch.setattr(vision_mod, "_client", lambda: client)
    return client


def test_parses_structured_analysis(monkeypatch):
    client = _patch(monkeypatch, [json.dumps(GOOD, ensure_ascii=False)])
    usage = {}
    result = vision_mod.classify_image(_DEMO, usage_out=usage)
    assert result == GOOD
    assert len(client.chat.completions.calls) == 1
    # картинка ушла в контент как data-uri
    _, messages = client.chat.completions.calls[0]
    image_part = messages[1]["content"][1]
    assert image_part["type"] == "image_url"
    assert image_part["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert usage["cost_rub"] == 0.08


def test_vision_model_pin_is_gemini_flash(monkeypatch):
    client = _patch(monkeypatch, [json.dumps(GOOD, ensure_ascii=False)])
    vision_mod.classify_image(_DEMO)
    model, _ = client.chat.completions.calls[0]
    assert model == "google/gemini-2.5-flash", "пин зрения из probe CC-04 — не менять молча"


def test_retries_on_invalid_json_with_reason_in_context(monkeypatch):
    client = _patch(monkeypatch, ["это не JSON", json.dumps(GOOD, ensure_ascii=False)])
    result = vision_mod.classify_image(_DEMO)
    assert result == GOOD
    assert len(client.chat.completions.calls) == 2
    retry_msg = client.chat.completions.calls[1][1][-1]["content"]
    assert "невалиден" in retry_msg


def test_retries_on_schema_violation(monkeypatch):
    bad = {"kind": "скриншот", "topic": "x", "numbers": [], "confidence": 0.5}
    client = _patch(monkeypatch, [json.dumps(bad, ensure_ascii=False),
                                  json.dumps(GOOD, ensure_ascii=False)])
    result = vision_mod.classify_image(_DEMO)
    assert result == GOOD
    assert len(client.chat.completions.calls) == 2


def test_two_bad_answers_degrade_to_unrecognized_not_crash(monkeypatch):
    client = _patch(monkeypatch, ["мусор", "снова мусор"])
    result = vision_mod.classify_image(_DEMO)
    assert result["kind"] == "unrecognized"
    assert result["confidence"] == 0
    assert len(client.chat.completions.calls) == 2


def test_broken_file_is_unrecognized_without_network(monkeypatch, tmp_path):
    def boom():
        raise AssertionError("сеть дёргаться не должна")

    monkeypatch.setattr(vision_mod, "_client", boom)
    broken = tmp_path / "IMG_2026.png"
    broken.write_bytes(b"this is not a png at all")
    result = vision_mod.classify_image(str(broken))
    assert result == vision_mod.UNRECOGNIZED
    missing = vision_mod.classify_image(str(tmp_path / "нет_такого.png"))
    assert missing["kind"] == "unrecognized"


def test_classify_images_maps_by_filename(monkeypatch):
    _patch(monkeypatch, [json.dumps(GOOD, ensure_ascii=False)])
    result = vision_mod.classify_images([_DEMO])
    assert result == {"demo.jpg": GOOD}
