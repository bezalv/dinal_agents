#!/usr/bin/env python3
"""
Контактный лист: колода слайд к слайду рядом с другой колодой.

Нужен человеку, а не машине: проверки говорят «претензий нет», а решение «лучше или хуже»
принимает владелец глазами. Лист собирается тем же браузером, что и колода, — отдельный
графический инструмент ради этого заводить незачем.
"""
import argparse
import base64
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.capture import Capture  # noqa: E402
from engine.css import stylesheet  # noqa: E402


def _uri(path):
    return 'data:image/png;base64,' + base64.b64encode(Path(path).read_bytes()).decode('ascii')


def build(dirs, out_jpg, title, labels, note=''):
    """Ряды по N колонок: колонка = папка со снимками, строка = один и тот же слайд.

    Двух колонок хватает для «мы против них», но разбор «было / стало / эталон» требует
    трёх — иначе читателю приходится держать третью картинку в голове.
    """
    columns = [sorted(Path(d).glob('*.png')) for d in dirs]
    width = int(2260 / len(columns)) - 20
    pairs = []
    for i in range(max(len(c) for c in columns)):
        cells = ''
        for column, label in zip(columns, labels):
            src = column[i] if i < len(column) else None
            inner = (f'<img src="{_uri(src)}" style="width:{width}px">' if src
                     else f'<div class="empty" style="width:{width}px"></div>')
            cells += (f'<figure style="width:{width}px">{inner}'
                      f'<figcaption>{label}</figcaption></figure>')
        pairs.append(f'<section class="pair"><h2><b>{i + 1:02d}</b></h2>'
                     f'<div class="row">{cells}</div></section>')

    html = f'''<!doctype html><html lang="ru"><head><meta charset="utf-8">
<style>{stylesheet(embed_fonts=True)}
  body {{ background: var(--surface-light); width: 2360px; padding: 48px; }}
  h1 {{ font-size: var(--type-h1-size); font-weight: var(--type-h1-weight);
       color: var(--color-strong); line-height: var(--type-h1-lh); }}
  .note {{ margin-top: 12px; font-size: var(--type-lead-size); color: var(--color-body);
          width: 1600px; line-height: var(--type-lead-lh); }}
  .pair {{ margin-top: 40px; }}
  .pair h2 {{ font-size: var(--type-h3-size); color: var(--color-strong); margin-bottom: 12px; }}
  .pair h2 b {{ color: var(--color-accent); }}
  .row {{ font-size: 0; white-space: nowrap; }}
  figure {{ display: inline-block; margin-right: 20px; vertical-align: top; }}
  figure:last-child {{ margin-right: 0; }}
  figure img {{ display: block; border: 1px solid var(--decor-line); }}
  figcaption {{ font-size: var(--type-small-size); color: var(--color-muted); margin-top: 8px; }}
  .empty {{ height: 619px; border: 1px dashed var(--decor-line); }}
</style></head><body>
<h1>{title}</h1><div class="note">{note}</div>{''.join(pairs)}</body></html>'''

    page = Path(out_jpg).with_suffix('.html')
    page.write_text(html, encoding='utf-8')
    with Capture() as cap:
        cap._page.set_viewport_size({'width': 2360, 'height': 1200})
        cap._page.goto(page.resolve().as_uri(), wait_until='load')
        cap._page.evaluate('document.fonts.ready')
        cap._page.screenshot(path=str(out_jpg), full_page=True, type='jpeg', quality=82)
    page.unlink()
    return out_jpg


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('dirs', nargs='+', help='папки со снимками — по одной на колонку')
    ap.add_argument('--out', required=True)
    ap.add_argument('--title', default='Сравнение')
    ap.add_argument('--labels', nargs='+', required=True)
    ap.add_argument('--note', default='')
    args = ap.parse_args()
    print(build(args.dirs, args.out, args.title, args.labels, args.note))
