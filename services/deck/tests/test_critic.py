"""CC-13 Ф1: vision-критик колоды.

Реального зрения здесь нет по правилу задачи — сеть только на гейте. Проверяется
обвязка: разбор ответа, отбраковка мусора, нумерация слайдов, устойчивость к отказу.
"""
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from pipeline import critic  # noqa: E402


@pytest.fixture
def png(tmp_path):
    """Настоящий PNG: критик отказывается работать с несуществующим файлом (и правильно)."""
    from PIL import Image
    p = tmp_path / "slide-01.png"
    Image.new("RGB", (320, 180), (0xFF, 0xFF, 0xFF)).save(p)
    return str(p)


class _Resp:
    """Минимальный двойник ответа клиента."""

    def __init__(self, content, cost=0.7):
        self.choices = [type("C", (), {"message": type("M", (), {"content": content})()})()]
        self._cost = cost

    def model_dump(self):
        return {"usage": {"prompt_tokens": 1000, "completion_tokens": 50, "cost_rub": self._cost}}


def _fake_client(monkeypatch, content):
    class _Completions:
        def create(self, **kw):
            return _Resp(content)

    class _Chat:
        completions = _Completions()

    class _Client:
        chat = _Chat()

    monkeypatch.setattr(critic, "_client", lambda: _Client())


def test_prompt_is_committed_and_teaches_the_design_code():
    """Условие честности фазы: промпт зафиксирован файлом, а не собран на лету.
    И он обязан знать приёмы дизайн-кода — иначе завалит проверку ложными срабатываниями."""
    text = critic._prompt()
    assert len(text) > 800
    for must in ("подложк", "Тёмный слайд", "воздух"):
        assert must in text, f"критик не предупреждён про приём: {must}"
    for cls in critic.CLASSES:
        assert cls in text, f"класс {cls} не описан в промпте"


def test_issue_carries_slide_class_and_actionable_text(monkeypatch, png):
    _fake_client(monkeypatch, '{"issues": [{"class": "media", "severity": "major", '
                              '"what": "скриншот занимает четверть ширины, подписи нечитаемы"}]}')
    usage = {}
    out = critic.review_slide(png, 7, usage_out=usage)
    assert out == [{"slide": 7, "class": "media", "severity": "major",
                    "what": "скриншот занимает четверть ширины, подписи нечитаемы"}]
    assert usage["cost_rub"] == 0.7, "стоимость критика обязана считаться отдельно"


def test_garbage_is_dropped_not_reported(monkeypatch, png):
    """Критик — advisory: его фантазия не должна попадать в отчёт и тем более ронять сборку."""
    _fake_client(monkeypatch, '{"issues": ['
                              '{"class": "vibes", "severity": "major", "what": "не нравится"},'
                              '{"class": "media", "severity": "ужасно", "what": "мелко"},'
                              '{"class": "media", "severity": "minor", "what": "мелко"},'
                              '{"class": "empty", "severity": "minor", '
                              '"what": "правая колонка пустая, слева всё"}]}')
    out = critic.review_slide(png, 2)
    assert [i["class"] for i in out] == ["empty"], \
        "чужой класс, чужая строгость и слишком короткое замечание отбрасываются"


def test_model_failure_never_breaks_the_build(monkeypatch, png):
    class _Boom:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    raise RuntimeError("сеть отвалилась")
    monkeypatch.setattr(critic, "_client", lambda: _Boom())
    assert critic.review_slide(png, 1) == []


def test_fake_mode_does_not_touch_the_network(monkeypatch):
    def _boom():
        raise AssertionError("в режиме fake сеть трогать нельзя")
    monkeypatch.setattr(critic, "_client", _boom)
    assert critic.review_slide("x.png", 1, mode="fake") == []
    assert critic.review_batch(["a.png", "b.png"], mode="fake") == []


def test_missing_render_is_not_a_crash():
    """Рендер не отдал страницу — критик молчит, а не валит сборку."""
    assert critic.review_slide("нет-такого.png", 1) == []


def test_batch_keeps_slide_numbers_from_the_model(monkeypatch, png):
    _fake_client(monkeypatch, '{"slides": ['
                              '{"slide": 3, "issues": [{"class": "hierarchy", "severity": "major",'
                              ' "what": "три числа одного веса, главного нет"}]},'
                              '{"slide": "нет", "issues": []}]}')
    out = critic.review_batch([png, png, png])
    assert [i["slide"] for i in out] == [3], "нечитаемый номер слайда отбрасывается"


def test_format_is_sorted_and_names_the_slide():
    lines = critic.format_issues([
        {"slide": 5, "class": "empty", "severity": "minor", "what": "низ пустует"},
        {"slide": 2, "class": "media", "severity": "major", "what": "скрин мелкий"},
    ])
    assert lines[0].startswith("Слайд 2") and "media/major" in lines[0]
    assert lines[1].startswith("Слайд 5")


def test_one_physical_defect_is_not_counted_twice():
    """CC-13 Ф1б: «слева перегружено, справа мелкий скриншот» — это переформулировка
    «скриншот мелкий», а не второе замечание. Считать их порознь значит завышать шум."""
    issues = [
        {"slide": 5, "class": "media", "severity": "major", "what": "скриншот зажат, детали нечитаемы"},
        {"slide": 5, "class": "balance", "severity": "minor", "what": "слева перегружено, справа мелкий скрин"},
        {"slide": 5, "class": "empty", "severity": "minor", "what": "правая часть пустует вокруг скрина"},
        {"slide": 3, "class": "empty", "severity": "minor", "what": "правая часть слайда пустует"},
    ]
    out = critic.dedupe_issues(issues)
    assert [(i["slide"], i["class"]) for i in out] == [(3, "empty"), (5, "media")]


def test_standalone_emptiness_survives_dedupe():
    """Узкое правило: пустота на слайде БЕЗ картинки — самостоятельный дефект, не дубль."""
    issues = [{"slide": 8, "class": "empty", "severity": "minor", "what": "низ слайда пустует"},
              {"slide": 8, "class": "hierarchy", "severity": "minor", "what": "все блоки одного веса"}]
    assert len(critic.dedupe_issues(issues)) == 2
