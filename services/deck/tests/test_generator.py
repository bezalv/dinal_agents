"""Оффлайн-тест генератора: маленькая спека -> .pptx с ожидаемым числом слайдов.

Реальный polza здесь НЕ дёргается (structurize не вызываем) — только сборка колоды
из готовой спеки через python-pptx. Соответствует правилу проекта: тяжёлый рендер-QA
делается глазами, а автотест лишь фиксирует, что .pptx собирается.
"""
import json
import sys
from pathlib import Path

from pptx import Presentation

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
import generator  # noqa: E402

TEMPLATE = _ROOT / "assets" / "template.pptx"
SPEC = _ROOT / "tests" / "fixtures" / "spec_demo.json"


def test_generate_demo_builds_expected_slides(tmp_path):
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    expected = len(spec["slides"])
    out = tmp_path / "deck.pptx"

    result = generator.generate(str(TEMPLATE), str(SPEC), str(out))

    assert out.is_file(), "деки не собралась"
    assert result["slides"] == expected
    assert isinstance(result["missing_photos"], list)
    # Файл открывается как валидный pptx с тем же числом слайдов.
    assert len(Presentation(str(out)).slides) == expected
