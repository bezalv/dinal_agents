"""CC-10 Фаза 0: шрифт Light Italic и бледный знак-watermark — фундамент рендера v3."""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from engine import brand  # noqa: E402

_FONTS = _ROOT / "engine" / "fonts"
_ASSETS = _ROOT / "engine" / "assets"


def test_light_italic_font_present_and_measurable():
    assert (_FONTS / "CoreSansM-35LightItalic.otf").is_file()
    assert brand._FONT_FILES["light-italic"] == "CoreSansM-35LightItalic.otf"
    font = brand._pil_font("light-italic", 60)
    assert font.getlength("продажами") > 0, "замер италика обязан работать (акцент-слово)"


def test_pale_mark_asset_exists_with_source_proportions():
    from PIL import Image
    pale = Image.open(_ASSETS / "mark_pale.png")
    # Пропорции знака святы (брендбук): 589x451 у исходника.
    assert abs(pale.width / pale.height - 589 / 451) < 0.01
    assert pale.mode == "RGBA", "форма знака живёт в альфе"


def test_pale_mark_is_actually_pale_and_warm():
    # Правка Сани: не грязное серо-зелёное. Все непрозрачные пиксели — светлые (min канал
    # высокий) и тёплой зелёной семьи (green >= red >= blue — салатный, не мятно-серый).
    from PIL import Image
    im = Image.open(_ASSETS / "mark_pale.png").convert("RGBA")
    px = im.load()
    darkest = 255
    for y in range(0, im.height, 7):
        for x in range(0, im.width, 7):
            r, g, b, a = px[x, y]
            if a < 200:
                continue
            darkest = min(darkest, r, g, b)
            assert g >= r >= b, f"пиксель ({x},{y}) не в тёплой зелёной семье: {(r, g, b)}"
    assert darkest >= 0xC8, f"знак недостаточно бледный: самый тёмный канал {darkest}"
